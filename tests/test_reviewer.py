"""Offline reviewer-control tests with no Qt or Anki runtime dependency."""

from __future__ import annotations

import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_MISSING = object()
_STUBBED_MODULES = (
    "aqt",
    "aqt.qt",
    "aqt.utils",
    "alx",
    "alx.logging",
    "alx.config",
    "alx.processing",
    "alx.ui",
    "alx.ui.bulk_dialog",
    "alx.reviewer",
)


DEFAULT_CONFIG = {
    "note_type": "Mining",
    "explanation_field": "Explanation",
    "explanation_audio_field": "ExplanationAudio",
    "disable_text_generation": False,
    "disable_audio": False,
    "hide_button": False,
}


class FakeNote(dict):
    def __init__(self, fields, note_type="Mining", note_id=11):
        super().__init__(fields)
        self.id = note_id
        self._note_type = note_type
        self.flush_calls = 0

    def note_type(self):
        return {"name": self._note_type}

    def flush(self):
        self.flush_calls += 1


class FakeCard:
    def __init__(self, note):
        self._note = note
        self.id = note.id
        self.load_calls = 0

    def note(self):
        return self._note

    def load(self):
        self.load_calls += 1


class FakeProgress:
    instances = []

    def __init__(self, *args, **kwargs):
        self.canceled = False
        self.values = []
        FakeProgress.instances.append(self)

    def setWindowTitle(self, *args, **kwargs):
        return None

    def setMinimumDuration(self, *args, **kwargs):
        return None

    def setAutoClose(self, *args, **kwargs):
        return None

    def setAutoReset(self, *args, **kwargs):
        return None

    def setWindowModality(self, *args, **kwargs):
        return None

    def setMinimumWidth(self, *args, **kwargs):
        return None

    def setValue(self, value):
        self.values.append(value)

    def setLabelText(self, *args, **kwargs):
        return None

    def show(self):
        return None

    def wasCanceled(self):
        return self.canceled

    def cancel(self):
        self.canceled = True


class FakeTimer:
    def __init__(self, *args, **kwargs):
        self.timeout = SimpleNamespace(connect=lambda callback: None)

    def start(self, *args, **kwargs):
        return None

    def stop(self):
        return None

    @staticmethod
    def singleShot(delay, callback):
        callback()


class FakeMessageBox:
    class Icon:
        Warning = 1
        Critical = 2

    class StandardButton:
        Ok = 1

    instances = []

    def __init__(self, *args, **kwargs):
        self.texts = []
        FakeMessageBox.instances.append(self)

    def setIcon(self, *args, **kwargs):
        return None

    def setWindowTitle(self, *args, **kwargs):
        return None

    def setText(self, text):
        self.texts.append(text)

    def setInformativeText(self, text):
        self.texts.append(text)

    def setDetailedText(self, *args, **kwargs):
        return None

    def setStandardButtons(self, *args, **kwargs):
        return None

    def exec(self):
        return 1


class FakeDialog:
    DialogCode = SimpleNamespace(Accepted=1, Rejected=0)
    instances = []
    accept_next = True
    options = (True, True, True, True)

    def __init__(self, parent=None, selected_notes=None):
        self.parent = parent
        self.selected_notes = list(selected_notes or [])
        self.title = None
        FakeDialog.instances.append(self)

    def setWindowTitle(self, title):
        self.title = title

    def exec(self):
        return self.DialogCode.Accepted if FakeDialog.accept_next else self.DialogCode.Rejected

    def get_generation_options(self):
        return FakeDialog.options


class ImmediateThread:
    def __init__(self, target=None, daemon=None):
        self.target = target

    def start(self):
        if self.target:
            self.target()


def _install_stubs():
    qt = SimpleNamespace(
        QApplication=SimpleNamespace(processEvents=lambda: None),
        QDialog=FakeDialog,
        QMessageBox=FakeMessageBox,
        QProgressDialog=FakeProgress,
        QTimer=FakeTimer,
        Qt=SimpleNamespace(
            WindowModality=SimpleNamespace(ApplicationModal=1),
            ApplicationModal=1,
        ),
    )
    mw = SimpleNamespace(
        state="review",
        reviewer=SimpleNamespace(
            card=None,
            state="answer",
            bottom=SimpleNamespace(web=SimpleNamespace(eval=Mock(), adjustHeightToFit=Mock())),
        ),
        taskman=SimpleNamespace(run_on_main=lambda callback: callback()),
    )
    sys.modules["aqt"] = SimpleNamespace(mw=mw)
    sys.modules["aqt.qt"] = qt
    sys.modules["aqt.utils"] = SimpleNamespace(tooltip=Mock())
    sys.modules["alx.logging"] = SimpleNamespace(debug_log=lambda *args, **kwargs: None)
    sys.modules["alx.config"] = SimpleNamespace(CONFIG=dict(DEFAULT_CONFIG))
    sys.modules["alx.processing"] = SimpleNamespace(process_note=Mock(return_value=(True, "ok")))
    sys.modules["alx.ui"] = SimpleNamespace()
    sys.modules["alx.ui.bulk_dialog"] = SimpleNamespace(BulkGenerationDialog=FakeDialog)
    return mw


def load_reviewer():
    _install_stubs()
    sys.modules.pop("alx.reviewer", None)
    return importlib.import_module("alx.reviewer")


class ReviewerControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_modules = {
            name: sys.modules.get(name, _MISSING) for name in _STUBBED_MODULES
        }
        cls.reviewer = load_reviewer()

    @classmethod
    def tearDownClass(cls):
        for name, module in cls._saved_modules.items():
            if module is _MISSING:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def setUp(self):
        FakeProgress.instances = []
        FakeMessageBox.instances = []
        FakeDialog.instances = []
        FakeDialog.accept_next = True
        FakeDialog.options = (True, True, True, True)
        self.reviewer.CONFIG.clear()
        self.reviewer.CONFIG.update(DEFAULT_CONFIG)
        self.reviewer._end_generation()
        self.mw = sys.modules["aqt"].mw
        self.mw.state = "review"
        self.mw.reviewer.state = "answer"
        self.mw.reviewer.bottom.web.eval.reset_mock()
        self.mw.reviewer.bottom.web.adjustHeightToFit.reset_mock()
        self.process_note = sys.modules["alx.processing"].process_note
        self.process_note.reset_mock()
        self.process_note.return_value = (True, "ok")
        self.process_note.side_effect = None
        self.tooltip = sys.modules["aqt.utils"].tooltip
        self.tooltip.reset_mock()

    def _show_card(self, fields, note_type="Mining"):
        note = FakeNote(fields, note_type=note_type)
        card = FakeCard(note)
        self.mw.reviewer.card = card
        return note, card

    def test_module_imports_without_qt_or_live_requests(self):
        self.assertNotIn("PyQt6", sys.modules)
        self.assertNotIn("PyQt5", sys.modules)
        self.assertTrue(hasattr(self.reviewer, "REVIEWER_CONTROL_JS"))

    def test_control_js_is_one_fixed_generate_button(self):
        js = self.reviewer.REVIEWER_CONTROL_JS
        self.assertIn("Generate explanation", js)
        self.assertIn("gpt-button-container", js)
        self.assertIn("pycmd('gpt_explanation')", js)
        self.assertIn("pycmd('gpt_button_resize')", js)
        self.assertIn("middle.insertBefore(container, middle.firstChild)", js)
        self.assertIn("getElementById('middle')", js)
        self.assertIn("button[data-ease], #ansbut", js)
        self.assertIn("#innertable { height: auto !important; }", js)
        self.assertIn("data-gpt-busy", js)
        self.assertNotIn("gpt-button-toggle", js)
        self.assertNotIn("gpt-button-collapse", js)
        self.assertNotIn("gpt-button-action-row", js)
        self.assertNotIn("setExpanded", js)
        self.assertNotIn("AI explanation", js)
        self.assertNotIn("aria-expanded", js)

    def test_add_button_injects_control_js(self):
        self.reviewer.add_button_to_reviewer()
        self.mw.reviewer.bottom.web.eval.assert_called_once_with(self.reviewer.REVIEWER_CONTROL_JS)

    def test_hide_button_skips_injection(self):
        self._show_card({"Explanation": "", "ExplanationAudio": ""})
        self.reviewer.CONFIG["hide_button"] = True
        self.reviewer.on_card_shown()
        self.mw.reviewer.bottom.web.eval.assert_not_called()

    def test_button_only_appears_for_matching_answer_cards(self):
        self._show_card({"Explanation": "", "ExplanationAudio": ""}, note_type="Other")
        self.reviewer.on_card_shown()
        self.mw.reviewer.bottom.web.eval.assert_not_called()

        self._show_card({"Explanation": "", "ExplanationAudio": ""})
        self.mw.reviewer.state = "question"
        self.reviewer.on_card_shown()
        self.mw.reviewer.bottom.web.eval.assert_not_called()

        self.mw.reviewer.state = "answer"
        self.reviewer.on_card_shown()
        self.mw.reviewer.bottom.web.eval.assert_called_once()

    def test_empty_enabled_fields_generate_without_overwrite_or_dialog(self):
        note, _card = self._show_card({"Explanation": "", "ExplanationAudio": "   "})
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["action"], "generate_missing")
        self.assertTrue(decision["generate_text"])
        self.assertTrue(decision["generate_audio"])
        self.assertFalse(decision["override_text"])
        self.assertFalse(decision["override_audio"])

        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()

        self.assertEqual(FakeDialog.instances, [])
        self.process_note.assert_called_once()
        args = self.process_note.call_args[0]
        self.assertIs(args[0], note)
        self.assertEqual(args[1:5], (True, True, False, False))

    def test_missing_audio_only_generates_audio_and_keeps_existing_text(self):
        note, _card = self._show_card(
            {"Explanation": "already written", "ExplanationAudio": ""}
        )
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["action"], "generate_missing")
        self.assertFalse(decision["generate_text"])
        self.assertTrue(decision["generate_audio"])
        self.assertFalse(decision["override_text"])
        self.assertFalse(decision["override_audio"])

        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()

        self.assertEqual(FakeDialog.instances, [])
        self.assertEqual(self.process_note.call_args[0][1:5], (False, True, False, False))
        self.assertEqual(note["Explanation"], "already written")

    def test_missing_text_only_generates_text_and_keeps_existing_audio(self):
        note, _card = self._show_card(
            {"Explanation": "", "ExplanationAudio": "[sound:keep.mp3]"}
        )
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["generate_text"], True)
        self.assertEqual(decision["generate_audio"], False)

        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()

        self.assertEqual(FakeDialog.instances, [])
        self.assertEqual(self.process_note.call_args[0][1:5], (True, False, False, False))
        self.assertEqual(note["ExplanationAudio"], "[sound:keep.mp3]")

    def test_existing_enabled_content_requires_overwrite_dialog(self):
        note, _card = self._show_card(
            {"Explanation": "kept", "ExplanationAudio": "[sound:kept.mp3]"}
        )
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["action"], "confirm_overwrite")

        FakeDialog.options = (True, False, True, False)
        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()

        self.assertEqual(len(FakeDialog.instances), 1)
        self.assertEqual(FakeDialog.instances[0].selected_notes, [note.id])
        self.assertEqual(self.process_note.call_args[0][1:5], (True, False, True, False))

    def test_canceled_overwrite_dialog_does_not_generate_or_change_note(self):
        note, card = self._show_card(
            {"Explanation": "kept", "ExplanationAudio": "[sound:kept.mp3]"}
        )
        FakeDialog.accept_next = False
        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()

        self.process_note.assert_not_called()
        self.assertEqual(note["Explanation"], "kept")
        self.assertEqual(note["ExplanationAudio"], "[sound:kept.mp3]")
        self.assertEqual(card.load_calls, 0)
        self.assertFalse(self.reviewer.generation_in_progress())

    def test_disabled_modes_are_skipped_and_both_disabled_does_not_generate(self):
        note = FakeNote({"Explanation": "", "ExplanationAudio": ""})
        self.reviewer.CONFIG["disable_text_generation"] = True
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["action"], "generate_missing")
        self.assertFalse(decision["generate_text"])
        self.assertTrue(decision["generate_audio"])

        self.reviewer.CONFIG["disable_audio"] = True
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["action"], "skip")
        self.assertEqual(decision["reason"], "both_disabled")

        self._show_card({"Explanation": "", "ExplanationAudio": ""})
        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()
        self.process_note.assert_not_called()
        self.assertEqual(FakeDialog.instances, [])
        self.tooltip.assert_called()

    def test_disabled_text_with_existing_audio_asks_before_overwrite(self):
        note = FakeNote({"Explanation": "", "ExplanationAudio": "[sound:kept.mp3]"})
        self.reviewer.CONFIG["disable_text_generation"] = True
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["action"], "confirm_overwrite")

    def test_whitespace_and_missing_fields_count_as_empty(self):
        note = FakeNote({"Explanation": "\n\t"})
        decision = self.reviewer.decide_reviewer_generation(note, self.reviewer.CONFIG)
        self.assertEqual(decision["action"], "generate_missing")
        self.assertTrue(decision["generate_text"])
        self.assertTrue(decision["generate_audio"])

    def test_double_click_is_ignored_while_generation_is_inflight(self):
        self._show_card({"Explanation": "", "ExplanationAudio": ""})
        self.assertTrue(self.reviewer._try_begin_generation())
        self.reviewer.process_current_card()
        self.process_note.assert_not_called()
        self.tooltip.assert_called_with("Explanation generation is already in progress.")
        self.reviewer._end_generation()

    def test_failed_generation_leaves_existing_note_data_in_place(self):
        note, card = self._show_card(
            {"Explanation": "", "ExplanationAudio": "[sound:keep.mp3]"}
        )
        self.process_note.return_value = (False, "network down")
        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()

        self.assertEqual(note["Explanation"], "")
        self.assertEqual(note["ExplanationAudio"], "[sound:keep.mp3]")
        self.assertEqual(card.load_calls, 0)
        self.assertTrue(FakeMessageBox.instances)
        self.assertFalse(self.reviewer.generation_in_progress())

    def test_process_note_exception_does_not_clear_note_fields(self):
        note, card = self._show_card(
            {"Explanation": "keep me", "ExplanationAudio": ""}
        )
        self.process_note.side_effect = RuntimeError("boom")
        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()

        self.assertEqual(note["Explanation"], "keep me")
        self.assertEqual(note["ExplanationAudio"], "")
        self.assertEqual(card.load_calls, 0)
        self.assertFalse(self.reviewer.generation_in_progress())

    def test_wrong_note_type_does_not_generate(self):
        self._show_card({"Explanation": "", "ExplanationAudio": ""}, note_type="Other")
        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()
        self.process_note.assert_not_called()
        self.assertFalse(self.reviewer.generation_in_progress())

    def test_bridge_handles_generation_and_resize_commands(self):
        self._show_card({"Explanation": "", "ExplanationAudio": ""})
        with patch.object(self.reviewer, "process_current_card") as process:
            handled = self.reviewer.on_js_message(False, "gpt_explanation", None)
            process.assert_called_once()
        self.assertEqual(handled, (True, None))

        handled = self.reviewer.on_js_message(False, ("gpt_button_resize", None), None)
        self.mw.reviewer.bottom.web.adjustHeightToFit.assert_called_once()
        self.assertEqual(handled, (True, None))

        self.assertEqual(self.reviewer.on_js_message("orig", "unrelated", None), "orig")

    def test_successful_generation_refreshes_card_and_clears_inflight_lock(self):
        _note, card = self._show_card({"Explanation": "", "ExplanationAudio": ""})
        with patch.object(self.reviewer.threading, "Thread", ImmediateThread):
            self.reviewer.process_current_card()
        self.assertEqual(card.load_calls, 1)
        self.assertFalse(self.reviewer.generation_in_progress())


if __name__ == "__main__":
    unittest.main()
