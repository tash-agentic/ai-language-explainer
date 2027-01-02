"""Offline UI handler tests for ConfigDialog profile import and export."""

from __future__ import annotations

import copy
import importlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alx.profiles import (
    CREDENTIAL_KEYS,
    MAX_EXTRA_FIELDS,
    MAX_PROFILE_FILE_BYTES,
    PROFILE_EXPORT_FORMAT,
    PROFILE_FILE_EXTENSION,
    PROFILE_KEYS,
    SHARED_KEYS,
    profile_values,
    save_profile_file,
)


ROOT = Path(__file__).resolve().parents[1]
PKG = "_test_addon_pkg"
SYNTHETIC_OPENAI = "test-openai-key"
SYNTHETIC_GEMINI = "test-gemini-key"


class _FakeMessageBox:
    class Icon:
        Question = 1

    class ButtonRole:
        AcceptRole = 1
        DestructiveRole = 2

    class StandardButton:
        Cancel = 3
        Yes = 4
        No = 5

    next_choice = "cancel"
    warning = Mock()
    critical = Mock()
    information = Mock()
    question = Mock()

    def __init__(self, parent=None):
        self.parent = parent
        self.buttons = {}
        self._clicked = None

    def setIcon(self, icon):
        self.icon = icon

    def setWindowTitle(self, title):
        self.title = title

    def setText(self, text):
        self.text = text

    def addButton(self, label, role=None):
        button = object()
        self.buttons[label] = button
        return button

    def setDefaultButton(self, button):
        self.default_button = button

    def exec(self):
        choice = type(self).next_choice
        if choice == "replace":
            self._clicked = self.buttons.get("Replace")
        elif choice == "as_new":
            self._clicked = self.buttons.get("Import as new")
        else:
            self._clicked = self.buttons.get(self.StandardButton.Cancel)
        return 0

    def clickedButton(self):
        return self._clicked


def _load_config_dialog_module():
    file_dialog = SimpleNamespace(getSaveFileName=Mock(), getOpenFileName=Mock())
    input_dialog = SimpleNamespace(getText=Mock())
    qt_stub = SimpleNamespace(
        QCheckBox=object,
        QDialog=object,
        QFileDialog=file_dialog,
        QHBoxLayout=object,
        QGridLayout=object,
        QLabel=object,
        QLineEdit=object,
        QInputDialog=input_dialog,
        QMessageBox=_FakeMessageBox,
        QPushButton=object,
        QSlider=object,
        QTextEdit=object,
        QVBoxLayout=object,
        QWidget=object,
        Qt=SimpleNamespace(TextFormat=SimpleNamespace(PlainText=0), Orientation=SimpleNamespace(Horizontal=1)),
    )
    aqt_stub = SimpleNamespace(
        mw=SimpleNamespace(addonManager=Mock()),
        qt=qt_stub,
        utils=SimpleNamespace(qconnect=Mock()),
    )
    spec = importlib.util.spec_from_file_location(
        PKG,
        ROOT / "__init__.py",
        submodule_search_locations=[str(ROOT)],
    )
    pkg = importlib.util.module_from_spec(spec)
    stubs = {
        PKG: pkg,
        "aqt": aqt_stub,
        "aqt.qt": qt_stub,
        "aqt.utils": aqt_stub.utils,
        "requests": SimpleNamespace(),
        f"{PKG}.alx.ui.ai_settings": SimpleNamespace(AISettings=object, ModelPicker=object),
        f"{PKG}.alx.ui.settings_layout": SimpleNamespace(
            SettingsTabs=object,
            VoicePicker=object,
            apply_style=Mock(),
            choice=Mock(),
            heading=Mock(),
            hint=Mock(),
        ),
        f"{PKG}.alx.ui.note_fields": SimpleNamespace(NoteFields=object),
        f"{PKG}.alx.ui.error_dialog": SimpleNamespace(ErrorDetailsDialog=object),
        f"{PKG}.alx.ui.bulk_dialog": SimpleNamespace(BulkGenerationDialog=object),
        f"{PKG}.api_handler": SimpleNamespace(
            generate_audio=Mock(),
            check_aivisspeech_running=Mock(),
            check_voicevox_running=Mock(),
            get_aivisspeech_voices=Mock(),
        ),
    }
    return stubs, file_dialog, input_dialog


class ConfigDialogProfileIOTests(unittest.TestCase):
    def setUp(self):
        _FakeMessageBox.warning = Mock()
        _FakeMessageBox.critical = Mock()
        _FakeMessageBox.information = Mock()
        _FakeMessageBox.question = Mock()
        _FakeMessageBox.next_choice = "cancel"

        stubs, self.file_dialog, self.input_dialog = _load_config_dialog_module()
        self._modules = patch.dict(sys.modules, stubs)
        self._modules.start()
        self.addCleanup(self._cleanup_modules)
        self.dialog_mod = importlib.import_module(f"{PKG}.alx.ui.config_dialog")

    def _cleanup_modules(self):
        for name in list(sys.modules):
            if name == PKG or name.startswith(f"{PKG}."):
                sys.modules.pop(name, None)
        self._modules.stop()

    def _make_dialog(self, profiles=None, active="Default", capture_ok=True):
        dialog = self.dialog_mod.ConfigDialog.__new__(self.dialog_mod.ConfigDialog)
        dialog.profiles = copy.deepcopy(profiles or {"Default": profile_values({"note_type": "Japanese"})})
        dialog.active = active
        dialog.capture_profile = Mock(return_value=capture_ok)
        dialog.shown = []

        def show_profile(name):
            dialog.active = name
            dialog.shown.append(name)

        dialog.show_profile = Mock(side_effect=show_profile)
        return dialog

    def test_export_appends_extension_and_omits_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw_dest = Path(tmp) / "my_export"
            expected_dest = Path(tmp) / f"my_export{PROFILE_FILE_EXTENSION}"
            self.file_dialog.getSaveFileName.return_value = (str(raw_dest), "")

            profile = profile_values({
                "note_type": "Japanese",
                "word_field": "Vocab",
                "extra_fields": [{"alias": "context", "field": "Notes"}],
                "text_provider": "gemini",
                "gemini_model": "gemini-3.8-flash",
                "tts_engine": "VoiceVox",
                "voicevox_style_id": 3,
            })
            profile["openai_key"] = SYNTHETIC_OPENAI
            dialog = self._make_dialog({"Japanese": profile}, active="Japanese")

            dialog.export_profile()

            dialog.capture_profile.assert_called_once()
            self.assertTrue(expected_dest.is_file())
            data = json.loads(expected_dest.read_text(encoding="utf-8"))
            self.assertEqual(data["name"], "Japanese")
            self.assertEqual(set(data["profile"]), set(PROFILE_KEYS))
            for key in SHARED_KEYS:
                self.assertNotIn(key, data["profile"])
            self.assertNotIn(SYNTHETIC_OPENAI, expected_dest.read_text(encoding="utf-8"))
            _FakeMessageBox.information.assert_called_once()
            _FakeMessageBox.critical.assert_not_called()

    def test_import_new_profile_stays_in_memory_without_touching_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / f"korean{PROFILE_FILE_EXTENSION}"
            save_profile_file(source, "Korean", {
                "note_type": "Korean",
                "word_field": "Word",
                "text_provider": "anthropic",
                "anthropic_model": "claude-sonnet-5-6",
                "openai_key": SYNTHETIC_OPENAI,
            })
            self.file_dialog.getOpenFileName.return_value = (str(source), "")
            self.dialog_mod.CONFIG["openai_key"] = SYNTHETIC_OPENAI
            self.dialog_mod.CONFIG["gemini_key"] = SYNTHETIC_GEMINI

            dialog = self._make_dialog()
            dialog.import_profile()

            self.assertIn("Korean", dialog.profiles)
            self.assertEqual(dialog.active, "Korean")
            self.assertEqual(dialog.profiles["Korean"]["note_type"], "Korean")
            self.assertEqual(dialog.profiles["Korean"]["anthropic_model"], "claude-sonnet-5-6")
            for key in CREDENTIAL_KEYS:
                self.assertNotIn(key, dialog.profiles["Korean"])
            self.assertEqual(self.dialog_mod.CONFIG["openai_key"], SYNTHETIC_OPENAI)
            self.assertEqual(self.dialog_mod.CONFIG["gemini_key"], SYNTHETIC_GEMINI)
            self.assertNotIn("Korean", self.dialog_mod.CONFIG.get("profiles", {}))

    def test_import_collision_replace_and_as_new_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / f"default{PROFILE_FILE_EXTENSION}"
            save_profile_file(source, "default", {
                "note_type": "Updated Note",
                "word_field": "Term",
            })
            self.file_dialog.getOpenFileName.return_value = (str(source), "")

            # Cancel leaves existing profile untouched.
            _FakeMessageBox.next_choice = "cancel"
            dialog = self._make_dialog({"Default": profile_values({"note_type": "Original"})})
            dialog.import_profile()
            self.assertEqual(dialog.profiles["Default"]["note_type"], "Original")
            self.assertEqual(list(dialog.profiles), ["Default"])

            # Replace overwrites the case-insensitive match in memory.
            _FakeMessageBox.next_choice = "replace"
            dialog = self._make_dialog({"Default": profile_values({"note_type": "Original"})})
            dialog.import_profile()
            self.assertEqual(dialog.profiles["Default"]["note_type"], "Updated Note")
            self.assertEqual(dialog.active, "Default")

            # Import as new proposes a deduplicated name and preserves the existing profile.
            _FakeMessageBox.next_choice = "as_new"
            self.input_dialog.getText.return_value = ("default (2)", True)
            dialog = self._make_dialog({"Default": profile_values({"note_type": "Original"})})
            dialog.import_profile()
            self.assertEqual(dialog.profiles["Default"]["note_type"], "Original")
            self.assertIn("default (2)", dialog.profiles)
            self.assertEqual(dialog.profiles["default (2)"]["note_type"], "Updated Note")
            self.assertEqual(dialog.active, "default (2)")

    def test_import_invalid_file_warns_without_mutating_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text('{"format": "wrong", "schema_version": 1, "profile": {}}', encoding="utf-8")
            self.file_dialog.getOpenFileName.return_value = (str(bad), "")
            dialog = self._make_dialog({"Default": profile_values({"note_type": "Original"})})

            dialog.import_profile()

            self.assertEqual(list(dialog.profiles), ["Default"])
            self.assertEqual(dialog.profiles["Default"]["note_type"], "Original")
            _FakeMessageBox.warning.assert_called_once()
            dialog.show_profile.assert_not_called()

    def test_export_confirms_overwrite_when_extension_is_appended(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw_dest = Path(tmp) / "existing"
            expanded = Path(tmp) / f"existing{PROFILE_FILE_EXTENSION}"
            expanded.write_text("keep original", encoding="utf-8")
            self.file_dialog.getSaveFileName.return_value = (str(raw_dest), "")

            # Declining overwrite leaves the original file intact.
            _FakeMessageBox.question.return_value = _FakeMessageBox.StandardButton.No
            dialog = self._make_dialog({"Default": profile_values({"note_type": "New"})})
            dialog.export_profile()
            _FakeMessageBox.question.assert_called_once()
            self.assertEqual(expanded.read_text(encoding="utf-8"), "keep original")
            _FakeMessageBox.information.assert_not_called()

            # Confirming overwrite replaces the file.
            _FakeMessageBox.question.reset_mock()
            _FakeMessageBox.question.return_value = _FakeMessageBox.StandardButton.Yes
            dialog.export_profile()
            _FakeMessageBox.question.assert_called_once()
            parsed = json.loads(expanded.read_text(encoding="utf-8"))
            self.assertEqual(parsed["profile"]["note_type"], "New")
            _FakeMessageBox.information.assert_called_once()

    def test_export_and_import_abort_when_capture_fails(self):
        dialog = self._make_dialog(capture_ok=False)
        dialog.export_profile()
        dialog.import_profile()
        self.file_dialog.getSaveFileName.assert_not_called()
        self.file_dialog.getOpenFileName.assert_not_called()

    def test_export_oversized_profile_warns_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / f"huge{PROFILE_FILE_EXTENSION}"
            dest.write_text("keep original", encoding="utf-8")
            self.file_dialog.getSaveFileName.return_value = (str(dest), "")
            dialog = self._make_dialog(
                {"Default": profile_values({"gpt_prompt": "x" * MAX_PROFILE_FILE_BYTES})}
            )
            dialog.export_profile()
            _FakeMessageBox.critical.assert_called_once()
            self.assertEqual(dest.read_text(encoding="utf-8"), "keep original")

    def test_import_extreme_speed_and_deep_nesting_warn_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            huge_speed = Path(tmp) / "huge_speed.json"
            huge_speed.write_text(
                json.dumps({
                    "format": PROFILE_EXPORT_FORMAT,
                    "schema_version": 1,
                    "name": "BadSpeed",
                    "profile": {"openai_tts_speed": 10 ** 401},
                }),
                encoding="utf-8",
            )
            self.file_dialog.getOpenFileName.return_value = (str(huge_speed), "")
            dialog = self._make_dialog({"Default": profile_values({"note_type": "Original"})})
            dialog.import_profile()
            self.assertEqual(list(dialog.profiles), ["Default"])
            _FakeMessageBox.warning.assert_called_once()

            _FakeMessageBox.warning.reset_mock()
            deep = Path(tmp) / "deep.json"
            deep.write_text("[" * 5000 + "1" + "]" * 5000, encoding="utf-8")
            self.file_dialog.getOpenFileName.return_value = (str(deep), "")
            dialog.import_profile()
            self.assertEqual(list(dialog.profiles), ["Default"])
            _FakeMessageBox.warning.assert_called_once()

    def test_save_after_import_commits_profile_and_preserves_all_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / f"korean{PROFILE_FILE_EXTENSION}"
            save_profile_file(source, "Korean", {
                "note_type": "Unavailable Deck",
                "word_field": "Vocab",
                "text_provider": "gemini",
                "gemini_model": "custom-model-2027",
            })
            self.file_dialog.getOpenFileName.return_value = (str(source), "")

            self.dialog_mod.CONFIG.update({
                "openai_key": SYNTHETIC_OPENAI,
                "gemini_key": SYNTHETIC_GEMINI,
                "anthropic_key": "test-anthropic-key",
                "elevenlabs_key": "test-elevenlabs-key",
                "update_channel": "nightly",
                "hide_expensive_models": True,
                "recommended_only": True,
                "profiles": {"Default": profile_values({"note_type": "Japanese"})},
                "active_profile": "Default",
            })
            dialog = self._make_dialog({"Default": profile_values({"note_type": "Japanese"})})
            dialog.ai = SimpleNamespace(
                changes=Mock(return_value={}),
                hide_expensive=SimpleNamespace(isChecked=Mock(return_value=True)),
                recommended=SimpleNamespace(isChecked=Mock(return_value=True)),
            )
            dialog.update_channel_combo = SimpleNamespace(currentData=Mock(return_value="nightly"))
            dialog.accept = Mock()
            save_mock = Mock()
            with patch.object(self.dialog_mod, "save_config", save_mock):
                dialog.import_profile()
                dialog.save_and_close()

            save_mock.assert_called_once()
            dialog.accept.assert_called_once()
            self.assertEqual(self.dialog_mod.CONFIG["active_profile"], "Korean")
            self.assertEqual(self.dialog_mod.CONFIG["note_type"], "Unavailable Deck")
            self.assertEqual(self.dialog_mod.CONFIG["gemini_model"], "custom-model-2027")
            self.assertEqual(self.dialog_mod.CONFIG["openai_key"], SYNTHETIC_OPENAI)
            self.assertEqual(self.dialog_mod.CONFIG["gemini_key"], SYNTHETIC_GEMINI)
            self.assertEqual(self.dialog_mod.CONFIG["anthropic_key"], "test-anthropic-key")
            self.assertEqual(self.dialog_mod.CONFIG["elevenlabs_key"], "test-elevenlabs-key")

    def test_import_rejects_excessive_extra_fields_and_surrogates_without_mutating(self):
        with tempfile.TemporaryDirectory() as tmp:
            too_many = Path(tmp) / "too_many.json"
            too_many.write_text(
                json.dumps({
                    "format": PROFILE_EXPORT_FORMAT,
                    "schema_version": 1,
                    "name": "Flood",
                    "profile": {
                        "extra_fields": [
                            {"alias": f"f_{i}", "field": f"Col_{i}"}
                            for i in range(MAX_EXTRA_FIELDS + 1)
                        ]
                    },
                }),
                encoding="utf-8",
            )
            self.file_dialog.getOpenFileName.return_value = (str(too_many), "")
            dialog = self._make_dialog({"Default": profile_values({"note_type": "Original"})})
            dialog.import_profile()
            self.assertEqual(list(dialog.profiles), ["Default"])
            self.assertEqual(dialog.profiles["Default"]["note_type"], "Original")
            _FakeMessageBox.warning.assert_called_once()
            dialog.show_profile.assert_not_called()

            _FakeMessageBox.warning.reset_mock()
            surrogate = Path(tmp) / "surrogate.json"
            surrogate.write_text(
                '{"format": "%s", "schema_version": 1, "name": "Bad", "profile": {"gpt_prompt": "Hi \\ud800"}}'
                % PROFILE_EXPORT_FORMAT,
                encoding="utf-8",
            )
            self.file_dialog.getOpenFileName.return_value = (str(surrogate), "")
            dialog.import_profile()
            self.assertEqual(list(dialog.profiles), ["Default"])
            _FakeMessageBox.warning.assert_called_once()
            dialog.show_profile.assert_not_called()


if __name__ == "__main__":
    unittest.main()
