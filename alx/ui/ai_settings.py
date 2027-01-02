"""Shared credentials and the per-profile text model picker."""

from aqt import mw
from aqt.qt import (
    QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget, Qt,
)
from aqt.utils import qconnect

from ..models import (
    DEFAULT_REASONING_LEVEL,
    PROVIDERS,
    RECOMMENDED,
    VALID_REASONING_LEVELS,
    higher_cost,
    normalize_reasoning_level,
    reasoning_hint,
    reasoning_level_label,
    reasoning_spec,
    suggestions,
)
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
        self.reasoning_levels = {}
        self._fallback_from = None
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
        self.reasoning_heading = heading("Reasoning level")
        layout.addWidget(self.reasoning_heading)
        self.reasoning = choice("Reasoning level")
        layout.addWidget(self.reasoning)
        self.reasoning_message = hint("")
        self.reasoning_message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.reasoning_message)
        qconnect(self.provider.currentIndexChanged, self.switch)
        qconnect(self.model.editTextChanged, self.on_model_changed)
        qconnect(self.reasoning.currentIndexChanged, self.on_reasoning_changed)
        qconnect(self.reasoning.activated, self.on_reasoning_changed)
        qconnect(self.refresh.clicked, self.fetch)
        qconnect(ai.hide_expensive.toggled, self.refill)
        qconnect(ai.recommended.toggled, self.refill)

    def load(self, values):
        self.models = {p: values.get(p + "_model") or PROFILE_DEFAULTS[p + "_model"] for p in PROVIDERS}
        self.reasoning_levels = {
            p: normalize_reasoning_level(values.get(p + "_reasoning_level"))
            for p in PROVIDERS
        }
        self.current = values.get("text_provider", "openai")
        if self.current not in PROVIDERS:
            self.current = "openai"
        self.provider.blockSignals(True)
        self.provider.setCurrentIndex(self.provider.findData(self.current))
        self.provider.blockSignals(False)
        self.refill(restore=True)

    def _effective_reasoning_level(self, provider):
        model = self.models.get(provider, "").strip()
        desired = normalize_reasoning_level(self.reasoning_levels.get(provider))
        spec = reasoning_spec(provider, model)
        if spec.accepts(desired):
            return desired
        return DEFAULT_REASONING_LEVEL

    def values(self):
        if self.current:
            self.models[self.current] = self.model.currentText().strip()
        return {
            "text_provider": self.current,
            **{p + "_model": m for p, m in self.models.items()},
            **{p + "_reasoning_level": self._effective_reasoning_level(p) for p in PROVIDERS},
        }

    def switch(self, *_args):
        if self.current:
            self.models[self.current] = self.model.currentText().strip()
            self.reasoning_levels[self.current] = self._effective_reasoning_level(self.current)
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
        self.update_reasoning()

    def on_model_changed(self, *_args):
        self.update_hint()
        self.update_reasoning()

    def on_reasoning_changed(self, *_args):
        if not self.current:
            return
        selected = self.reasoning.currentData()
        if isinstance(selected, str):
            self.reasoning_levels[self.current] = selected
        self._fallback_from = None
        self.update_reasoning_hint()

    def update_reasoning(self):
        if not self.current:
            return
        model = self.model.currentText().strip()
        spec = reasoning_spec(self.current, model)
        desired = normalize_reasoning_level(self.reasoning_levels.get(self.current))
        self.reasoning.blockSignals(True)
        self.reasoning.clear()
        fallback_from = None
        if not spec.supported:
            label = "Not supported" if spec.known else reasoning_level_label(DEFAULT_REASONING_LEVEL)
            self.reasoning.addItem(label, DEFAULT_REASONING_LEVEL)
            self.reasoning.setCurrentIndex(0)
            self.reasoning.setEnabled(False)
        else:
            self.reasoning.setEnabled(True)
            self.reasoning.addItem(
                reasoning_level_label(DEFAULT_REASONING_LEVEL, default_level=spec.default_level),
                DEFAULT_REASONING_LEVEL,
            )
            for level in spec.levels:
                self.reasoning.addItem(reasoning_level_label(level), level)
            if spec.accepts(desired):
                index = self.reasoning.findData(desired)
                self.reasoning.setCurrentIndex(index if index >= 0 else 0)
            else:
                self.reasoning.setCurrentIndex(0)
                if desired in VALID_REASONING_LEVELS:
                    fallback_from = desired
        self.reasoning.blockSignals(False)
        self._fallback_from = fallback_from
        self.update_reasoning_hint()

    def update_reasoning_hint(self):
        if not self.current:
            return
        model = self.model.currentText().strip()
        spec = reasoning_spec(self.current, model)
        selected = self.reasoning.currentData() or DEFAULT_REASONING_LEVEL
        text = reasoning_hint(spec, selected)
        if self._fallback_from and selected == DEFAULT_REASONING_LEVEL and spec.supported:
            prev_label = reasoning_level_label(self._fallback_from)
            text = f"{prev_label} isn't supported by this model. {text}"
        self.reasoning_message.setText(text)
        self.reasoning.setAccessibleDescription(text)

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
