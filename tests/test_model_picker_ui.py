"""Offline UI tests for ModelPicker reasoning level accuracy and state."""

from __future__ import annotations

import importlib
import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alx.profiles import PROFILE_DEFAULTS


ROOT = Path(__file__).resolve().parents[1]
PKG = "_test_model_picker_pkg"


class _FakeSignal:
    def __init__(self):
        self._callbacks = []

    def connect(self, callback):
        self._callbacks.append(callback)

    def emit(self, *args):
        for cb in list(self._callbacks):
            cb(*args)


class _FakeWidget:
    def __init__(self, *args, **kwargs):
        self._enabled = True
        self._visible = True
        self._tooltip = ""
        self._accessible_name = ""
        self._accessible_desc = ""

    def setEnabled(self, enabled):
        self._enabled = bool(enabled)

    def isEnabled(self):
        return self._enabled

    def setToolTip(self, text):
        self._tooltip = text

    def setAccessibleName(self, name):
        self._accessible_name = name

    def setAccessibleDescription(self, desc):
        self._accessible_desc = desc

    def accessibleDescription(self):
        return self._accessible_desc

    def window(self):
        return SimpleNamespace(isVisible=lambda: True)


class _FakeLayout:
    def __init__(self, *args, **kwargs):
        self.items = []

    def setContentsMargins(self, *args):
        pass

    def addWidget(self, widget, *args):
        self.items.append(widget)

    def addLayout(self, layout, *args):
        self.items.append(layout)

    def addStretch(self):
        pass

    def addRow(self, label, field):
        self.items.append((label, field))


class _FakeLabel(_FakeWidget):
    def __init__(self, text=""):
        super().__init__()
        self._text = text
        self._text_format = None

    def setText(self, text):
        self._text = text

    def text(self):
        return self._text

    def setTextFormat(self, fmt):
        self._text_format = fmt

    def textFormat(self):
        return self._text_format


class _FakeLineEdit(_FakeWidget):
    class EchoMode:
        Password = 1

    def __init__(self, text=""):
        super().__init__()
        self._text = text
        self._modified = False

    def setEchoMode(self, mode):
        pass

    def setPlaceholderText(self, text):
        self._placeholder = text

    def setText(self, text):
        self._text = text

    def text(self):
        return self._text

    def isModified(self):
        return self._modified


class _FakeCheckBox(_FakeWidget):
    def __init__(self, caption=""):
        super().__init__()
        self._checked = False
        self.toggled = _FakeSignal()

    def setChecked(self, checked):
        checked = bool(checked)
        if checked != self._checked:
            self._checked = checked
            self.toggled.emit(checked)

    def isChecked(self):
        return self._checked


class _FakePushButton(_FakeWidget):
    def __init__(self, text=""):
        super().__init__()
        self._text = text
        self.clicked = _FakeSignal()

    def setText(self, text):
        self._text = text


class _FakeComboBox(_FakeWidget):
    class InsertPolicy:
        NoInsert = 0

    def __init__(self, label=""):
        super().__init__()
        self._items = []
        self._index = -1
        self._text = ""
        self._editable = False
        self._blocked = False
        self._line_edit = _FakeLineEdit()
        self.currentIndexChanged = _FakeSignal()
        self.activated = _FakeSignal()
        self.editTextChanged = _FakeSignal()

    def setEditable(self, editable):
        self._editable = bool(editable)

    def setInsertPolicy(self, policy):
        pass

    def setCompleter(self, completer):
        pass

    def lineEdit(self):
        return self._line_edit

    def blockSignals(self, blocked):
        self._blocked = bool(blocked)

    def addItem(self, text, data=None):
        self._items.append((text, data))
        if self._index < 0:
            self._index = 0
            self._text = text

    def addItems(self, texts):
        for text in texts:
            self.addItem(text, None)

    def clear(self):
        self._items.clear()
        self._index = -1
        self._text = ""

    def count(self):
        return len(self._items)

    def findData(self, value):
        for idx, (_, data) in enumerate(self._items):
            if data == value:
                return idx
        return -1

    def findText(self, text):
        for idx, (label, _) in enumerate(self._items):
            if label == text:
                return idx
        return -1

    def currentData(self):
        if 0 <= self._index < len(self._items):
            return self._items[self._index][1]
        return None

    def currentText(self):
        if self._editable:
            return self._text
        if 0 <= self._index < len(self._items):
            return self._items[self._index][0]
        return ""

    def itemData(self, index):
        return self._items[index][1]

    def itemText(self, index):
        return self._items[index][0]

    def setCurrentIndex(self, index):
        changed = index != self._index
        self._index = index
        if 0 <= index < len(self._items):
            self._text = self._items[index][0]
        if not self._blocked and changed:
            self.currentIndexChanged.emit(index)
            if self._editable:
                self.editTextChanged.emit(self._text)

    def activate(self, index):
        self.setCurrentIndex(index)
        if not self._blocked:
            self.activated.emit(index)

    def setEditText(self, text):
        self._text = text
        if not self._blocked:
            self.editTextChanged.emit(text)


def _load_ai_settings_module():
    qt_stub = SimpleNamespace(
        QCheckBox=_FakeCheckBox,
        QComboBox=_FakeComboBox,
        QHBoxLayout=_FakeLayout,
        QLineEdit=_FakeLineEdit,
        QMessageBox=SimpleNamespace(warning=Mock()),
        QPushButton=_FakePushButton,
        QVBoxLayout=_FakeLayout,
        QWidget=_FakeWidget,
        Qt=SimpleNamespace(TextFormat=SimpleNamespace(PlainText=1)),
    )
    aqt_stub = SimpleNamespace(
        mw=SimpleNamespace(taskman=SimpleNamespace(run_in_background=Mock())),
        qt=qt_stub,
        utils=SimpleNamespace(qconnect=lambda sig, fn: sig.connect(fn)),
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
        f"{PKG}.alx.ui.bulk_dialog": SimpleNamespace(BulkGenerationDialog=object),
        f"{PKG}.alx.ui.config_dialog": SimpleNamespace(ConfigDialog=object),
        f"{PKG}.alx.ui.error_dialog": SimpleNamespace(ErrorDetailsDialog=object),
        f"{PKG}.alx.ui.settings_layout": SimpleNamespace(
            WrappingCheckBox=_FakeCheckBox,
            choice=lambda label: _FakeComboBox(label),
            form_layout=lambda: _FakeLayout(),
            heading=lambda text: _FakeLabel(text),
            hint=lambda text: _FakeLabel(text),
        ),
    }
    return stubs


class ModelPickerReasoningTests(unittest.TestCase):
    def setUp(self):
        stubs = _load_ai_settings_module()
        self._modules = patch.dict(sys.modules, stubs)
        self._modules.start()
        self.addCleanup(self._cleanup)
        self.mod = importlib.import_module(f"{PKG}.alx.ui.ai_settings")
        self.ai = self.mod.AISettings()
        self.ai.load({"recommended_only": False, "hide_expensive_models": False})
        self.picker = self.mod.ModelPicker(self.ai)

    def _cleanup(self):
        for name in list(sys.modules):
            if name == PKG or name.startswith(f"{PKG}."):
                sys.modules.pop(name, None)
        self._modules.stop()

    def _reasoning_items(self):
        return [
            self.picker.reasoning.itemData(i)
            for i in range(self.picker.reasoning.count())
        ]

    def test_reasoning_dropdown_updates_accurately_per_model(self):
        self.picker.load(dict(PROFILE_DEFAULTS))
        self.assertTrue(self.picker.reasoning.isEnabled())
        self.assertEqual(
            self._reasoning_items(),
            ["default", "none", "low", "medium", "high", "xhigh", "max"],
        )
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (medium)")

        # Switching to gpt-6.3-astra removes 'none'.
        self.picker.model.setEditText("gpt-6.3-astra")
        self.assertEqual(
            self._reasoning_items(),
            ["default", "low", "medium", "high", "xhigh", "max"],
        )

        # Switching to gpt-5 offers minimal..high.
        self.picker.model.setEditText("gpt-5")
        self.assertEqual(
            self._reasoning_items(),
            ["default", "minimal", "low", "medium", "high"],
        )

        # Switching to gpt-4.1 disables the reasoning selector.
        self.picker.model.setEditText("gpt-4.1")
        self.assertFalse(self.picker.reasoning.isEnabled())
        self.assertEqual(self.picker.reasoning.currentText(), "Not supported")
        self.assertEqual(self.picker.values()["openai_reasoning_level"], "default")

    def test_unsupported_selection_falls_back_cleanly_without_losing_choice_while_browsing(self):
        self.picker.load({
            **PROFILE_DEFAULTS,
            "text_provider": "openai",
            "openai_model": "gpt-6.3-astra",
            "openai_reasoning_level": "max",
        })
        self.assertEqual(self.picker.reasoning.currentData(), "max")

        # Switching to gpt-5 falls back to default and notifies the user.
        self.picker.model.setEditText("gpt-5")
        self.assertEqual(self.picker.reasoning.currentData(), "default")
        self.assertIn("Max isn't supported", self.picker.reasoning_message.text())
        self.assertEqual(self.picker.values()["openai_reasoning_level"], "default")

        # Moving back to gpt-6.2-sol before touching the dropdown restores 'max'.
        self.picker.model.setEditText("gpt-6.2-sol")
        self.assertEqual(self.picker.reasoning.currentData(), "max")
        self.assertEqual(self.picker.values()["openai_reasoning_level"], "max")

        # Deliberately re-selecting index 0 (Model default) after fallback clears 'max'.
        self.picker.model.setEditText("gpt-5")
        self.assertEqual(self.picker.reasoning.currentData(), "default")
        self.picker.reasoning.activate(0)
        self.assertNotIn("Max isn't supported", self.picker.reasoning_message.text())
        self.picker.model.setEditText("gpt-6.2-sol")
        self.assertEqual(self.picker.reasoning.currentData(), "default")
        self.assertEqual(self.picker.values()["openai_reasoning_level"], "default")

    def test_provider_switching_preserves_independent_reasoning_levels(self):
        self.picker.load({
            **PROFILE_DEFAULTS,
            "text_provider": "openai",
            "openai_model": "gpt-6-luna",
            "openai_reasoning_level": "none",
            "gemini_model": "gemini-3.8-flash",
            "gemini_reasoning_level": "high",
            "anthropic_model": "claude-haiku-4-5",
            "anthropic_reasoning_level": "medium",
        })
        self.assertEqual(self.picker.reasoning.currentData(), "none")

        # Switch to Gemini -> gemini-3.8-flash (no minimal) with 'high' selected.
        self.picker.provider.setCurrentIndex(self.picker.provider.findData("gemini"))
        self.assertEqual(self._reasoning_items(), ["default", "low", "medium", "high"])
        self.assertEqual(self.picker.reasoning.currentData(), "high")

        # Change Gemini model to gemini-2.5-pro -> budget levels without 'off'.
        self.picker.model.setEditText("gemini-2.5-pro")
        self.assertEqual(
            self._reasoning_items(),
            ["default", "low", "medium", "high", "dynamic"],
        )
        self.assertEqual(self.picker.reasoning.currentData(), "high")
        self.assertIn("32,768", self.picker.reasoning_message.text())

        # Switch to Anthropic -> claude-haiku-4-5 (manual budget) with 'medium' selected.
        self.picker.provider.setCurrentIndex(self.picker.provider.findData("anthropic"))
        self.assertEqual(self._reasoning_items(), ["default", "off", "low", "medium", "high"])
        self.assertEqual(self.picker.reasoning.currentData(), "medium")
        self.assertIn("4,096", self.picker.reasoning_message.text())

        # Pick 'low' on Anthropic and switch back to OpenAI -> OpenAI still has 'none'.
        self.picker.reasoning.setCurrentIndex(self.picker.reasoning.findData("low"))
        self.picker.provider.setCurrentIndex(self.picker.provider.findData("openai"))
        self.assertEqual(self.picker.reasoning.currentData(), "none")

        values = self.picker.values()
        self.assertEqual(values["openai_reasoning_level"], "none")
        self.assertEqual(values["gemini_reasoning_level"], "high")
        self.assertEqual(values["anthropic_reasoning_level"], "low")

    def test_unknown_model_exposes_provider_levels_with_plain_text_hint(self):
        self.picker.load({**PROFILE_DEFAULTS, "text_provider": "openai"})
        self.picker.model.setEditText("<b>future-model</b>")
        self.assertTrue(self.picker.reasoning.isEnabled())
        self.assertIn("xhigh", self._reasoning_items())
        self.assertIn("Unrecognized model ID", self.picker.reasoning_message.text())
        self.assertEqual(self.picker.reasoning_message.textFormat(), 1)

    def test_toggling_filters_preserves_selected_reasoning_level(self):
        self.picker.load({
            **PROFILE_DEFAULTS,
            "text_provider": "openai",
            "openai_model": "gpt-6-luna",
            "openai_reasoning_level": "high",
        })
        self.ai.recommended.setChecked(True)
        self.ai.hide_expensive.setChecked(True)
        self.assertEqual(self.picker.reasoning.currentData(), "high")
        self.assertEqual(self.picker.values()["openai_reasoning_level"], "high")

    def test_claude_46_47_and_gemini_3_flash_preview_display_accurate_defaults(self):
        self.picker.load({
            **PROFILE_DEFAULTS,
            "text_provider": "anthropic",
            "anthropic_model": "claude-opus-4-7",
        })
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (off)")
        self.assertIn("off", self._reasoning_items())

        self.picker.model.setEditText("claude-sonnet-4-6")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (off)")
        self.assertIn("off", self._reasoning_items())
        self.assertNotIn("xhigh", self._reasoning_items())

        self.picker.model.setEditText("claude-sonnet-5-5")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (high)")
        self.assertIn("between_tools", self._reasoning_items())
        self.assertNotIn("off", self._reasoning_items())
        self.picker.reasoning.activate(self.picker.reasoning.findData("between_tools"))
        self.assertIn("between_tools", self.picker.reasoning_message.text())

        self.picker.model.setEditText("claude-opus-5")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (high)")
        self.assertIn("off", self._reasoning_items())

        self.picker.model.setEditText("claude-sonnet-5")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (high)")
        self.assertIn("off", self._reasoning_items())

        self.picker.model.setEditText("claude-opus-4-5")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (off)")
        self.picker.reasoning.activate(self.picker.reasoning.findData("high"))
        self.assertIn("high effort", self.picker.reasoning_message.text())

        self.picker.model.setEditText("claude-mythos-preview")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (high)")
        self.assertNotIn("xhigh", self._reasoning_items())
        self.assertNotIn("off", self._reasoning_items())

        self.picker.provider.setCurrentIndex(self.picker.provider.findData("gemini"))
        self.picker.model.setEditText("gemini-3-flash-preview")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (high)")

        self.picker.provider.setCurrentIndex(self.picker.provider.findData("openai"))
        self.picker.model.setEditText("gpt-5.5-pro")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (high)")
        self.picker.model.setEditText("gpt-5.4-pro")
        self.assertEqual(self.picker.reasoning.itemText(0), "Model default (medium)")


if __name__ == "__main__":
    unittest.main()
