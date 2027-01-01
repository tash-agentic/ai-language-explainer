"""Shared credentials and the per-profile text model picker."""

from aqt import mw
from aqt.qt import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget, Qt,
)
from aqt.utils import qconnect

from ..models import PROVIDERS, higher_cost, suggestions
from ..profiles import PROFILE_DEFAULTS
from ..providers import list_models


def hint(text):
    label = QLabel(text)
    label.setWordWrap(True)
    return label


class AISettings(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<b>API keys</b>"))
        layout.addWidget(hint(
            "Keys are shared by every profile and stored locally in Anki’s add-on settings. "
            "OpenAI also supplies the key for OpenAI speech."
        ))
        form = QFormLayout()
        self.keys = {}
        for provider, name in {**PROVIDERS, "elevenlabs": "ElevenLabs"}.items():
            field = QLineEdit()
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setPlaceholderText("Optional")
            field.setAccessibleName(name + " API key")
            self.keys[provider + "_key"] = field
            form.addRow(name, field)
        layout.addLayout(form)
        layout.addSpacing(10)
        layout.addWidget(QLabel("<b>Model picker</b>"))
        self.hide_expensive = QCheckBox("Hide higher-cost models in suggestions")
        layout.addWidget(self.hide_expensive)
        layout.addWidget(hint(
            "This filter uses model families. It doesn’t block saved or typed IDs. "
            "Check your provider’s prices before processing a batch."
        ))
        layout.addStretch()

    def load(self, config):
        for key, field in self.keys.items():
            field.setText(config.get(key) or "")
        self.hide_expensive.setChecked(config.get("hide_expensive_models", True))

    def changes(self):
        # Never rewrite an untouched credential, including when switching profiles.
        return {key: field.text().strip() for key, field in self.keys.items() if field.isModified()}


class ModelPicker(QWidget):
    def __init__(self, ai):
        super().__init__()
        self.ai = ai
        self.fetched = {}
        self.models = {}
        self.current = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.provider = QComboBox()
        self.provider.setAccessibleName("Text provider")
        for code, label in PROVIDERS.items():
            self.provider.addItem(label, code)
        self.model = QComboBox()
        self.model.setAccessibleName("Text model")
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(14)
        self.model.lineEdit().setPlaceholderText("Choose or type a model ID")
        self.refresh = QPushButton("Fetch models")
        self.refresh.setToolTip("Request the model list using the key on AI Preferences")
        row.addWidget(self.provider)
        row.addWidget(self.model, 1)
        row.addWidget(self.refresh)
        layout.addLayout(row)
        self.message = hint("")
        layout.addWidget(self.message)
        qconnect(self.provider.currentIndexChanged, self.switch)
        qconnect(self.model.editTextChanged, self.update_hint)
        qconnect(self.refresh.clicked, self.fetch)
        qconnect(ai.hide_expensive.toggled, self.refill)

    def load(self, values):
        self.models = {p: values.get(p + "_model") or PROFILE_DEFAULTS[p + "_model"] for p in PROVIDERS}
        self.current = values.get("text_provider", "openai")
        if self.current not in PROVIDERS:
            self.current = "openai"
        self.provider.blockSignals(True)
        self.provider.setCurrentIndex(self.provider.findData(self.current))
        self.provider.blockSignals(False)
        self.refill(restore=True)

    def values(self):
        self.models[self.current] = self.model.currentText().strip()
        return {"text_provider": self.current, **{p + "_model": m for p, m in self.models.items()}}

    def switch(self):
        self.values()
        self.current = self.provider.currentData()
        self.refill(restore=True)

    def refill(self, *args, restore=False):
        if not self.current:
            return
        selected = self.models[self.current] if restore else self.model.currentText()
        names = suggestions(self.current, self.fetched.get(self.current, []), self.ai.hide_expensive.isChecked())
        self.model.blockSignals(True)
        self.model.clear()
        self.model.addItems(names)
        self.model.setCurrentIndex(self.model.findText(selected))
        self.model.setEditText(selected)
        self.model.blockSignals(False)
        self.update_hint()

    def update_hint(self):
        model = self.model.currentText().strip()
        if higher_cost(model):
            self.message.setText("<b>Higher cost.</b> Check pricing before generating, especially in batches.")
        elif model and self.model.findText(model) < 0:
            self.message.setText("Custom model ID. Verify availability and pricing with your provider.")
        else:
            self.message.setText("Choose a suggestion or type an exact model ID. Availability depends on your account.")

    def fetch(self):
        provider = self.current
        key = self.ai.keys[provider + "_key"].text().strip()
        if not key:
            QMessageBox.warning(self, "Missing key", "Enter the provider’s key on AI Preferences first.")
            return
        self.refresh.setEnabled(False)
        self.refresh.setText("Fetching…")

        def done(future):
            # The picker can be on a hidden tab, or its dialog already closed.
            try:
                if not self.window().isVisible():
                    return
            except RuntimeError:
                # Qt has already destroyed the dialog.
                return
            self.refresh.setEnabled(True)
            self.refresh.setText("Fetch models")
            if self.ai.keys[provider + "_key"].text().strip() != key:
                return
            try:
                names = future.result()
            except (ValueError, RuntimeError, OSError):
                if provider == self.current:
                    QMessageBox.warning(self, "Models unavailable", "Check the provider key, network and model-list permissions.")
                return
            self.fetched[provider] = names
            if provider != self.current:
                return
            self.refill()
            if not names:
                self.message.setText("No text models returned. You can still enter a model ID.")

        mw.taskman.run_in_background(lambda: list_models(provider, key), done, uses_collection=False)
