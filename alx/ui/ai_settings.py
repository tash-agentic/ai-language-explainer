"""Shared credentials and the per-profile text model picker."""

from aqt import mw
from aqt.qt import (
    QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)
from aqt.utils import qconnect

from ..models import PROVIDERS, RECOMMENDED, higher_cost, suggestions
from ..profiles import PROFILE_DEFAULTS
from ..providers import list_models
from .settings_layout import WrappingCheckBox, choice, form_layout, heading, hint


class AISettings(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(heading("Model suggestions"))
        self.recommended = WrappingCheckBox("Only show recommended models")
        self.hide_expensive = WrappingCheckBox("Hide higher-cost models")
        layout.addWidget(self.recommended)
        layout.addWidget(self.hide_expensive)
        layout.addWidget(hint(
            "Show models suited to explaining words in context. Neither filter changes your chosen model."
        ))
        layout.addWidget(heading("API keys"))
        layout.addWidget(hint(
            "Shared across profiles and stored locally. OpenAI speech uses the OpenAI key."
        ))
        form = form_layout()
        self.keys = {}
        for provider, name in {**PROVIDERS, "elevenlabs": "ElevenLabs"}.items():
            field = QLineEdit()
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setPlaceholderText("Optional")
            field.setAccessibleName(name + " API key")
            self.keys[provider + "_key"] = field
            form.addRow(name, field)
        layout.addLayout(form)
        layout.addStretch()

    def load(self, config):
        for key, field in self.keys.items():
            field.setText(config.get(key) or "")
        self.recommended.setChecked(config.get("recommended_only", True))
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
        self.provider = choice("Text provider")
        for code, label in PROVIDERS.items():
            self.provider.addItem(label, code)
        self.model = choice("Text model")
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setCompleter(None)
        self.model.lineEdit().setPlaceholderText("Choose or type a model ID")
        self.refresh = QPushButton("Fetch models")
        self.refresh.setToolTip("Request the model list using the key on AI Preferences")
        row.addWidget(self.provider, 1)
        row.addWidget(self.refresh)
        layout.addLayout(row)
        layout.addWidget(self.model)
        self.quick_filter = QCheckBox("Recommended only")
        self.quick_filter.setToolTip("Shared with AI Preferences across all profiles")
        qconnect(self.quick_filter.toggled, ai.recommended.setChecked)
        qconnect(ai.recommended.toggled, self.quick_filter.setChecked)
        layout.addWidget(self.quick_filter)
        self.message = hint("")
        layout.addWidget(self.message)
        qconnect(self.provider.currentIndexChanged, self.switch)
        qconnect(self.model.editTextChanged, self.update_hint)
        qconnect(self.refresh.clicked, self.fetch)
        qconnect(ai.hide_expensive.toggled, self.refill)
        qconnect(ai.recommended.toggled, self.refill)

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
        names = suggestions(
            self.current, self.fetched.get(self.current, []),
            self.ai.hide_expensive.isChecked(), self.ai.recommended.isChecked(),
        )
        self.model.blockSignals(True)
        self.model.clear()
        self.model.addItems(names)
        self.model.setCurrentIndex(self.model.findText(selected))
        self.model.setEditText(selected)
        self.model.blockSignals(False)
        self.update_hint()

    def update_hint(self):
        model = self.model.currentText().strip()
        reason = RECOMMENDED[self.current].get(model, "")
        if self.model.findText(model) < 0 and model:
            reason = "This ID is outside the list. It stays active until you change it. Check availability and pricing."
        if higher_cost(model):
            reason = "<b>Higher cost.</b> " + reason
        if self.ai.recommended.isChecked() and self.ai.hide_expensive.isChecked() and self.model.count() == 1:
            reason += " Show higher-cost models in AI Preferences for more options."
        self.message.setText(reason or "Choose a model or type its exact ID. Check availability and pricing.")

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
            elif self.ai.recommended.isChecked():
                self.message.setText(self.message.text() + " Turn off Recommended only to browse other models.")

        mw.taskman.run_in_background(lambda: list_models(provider, key), done, uses_collection=False)
