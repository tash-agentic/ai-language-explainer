"""Profile-local note mappings with optional named prompt inputs."""

from aqt.qt import (
    QAbstractItemView, QComboBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTableWidget, QVBoxLayout, QWidget,
)
from aqt.utils import qconnect

from ..config import get_fields_for_note_type, get_note_types
from ..prompts import validate_extra_fields


def select(combo, name):
    # Keep unavailable mappings visible when editing a profile from another collection.
    if name:
        if combo.findText(name) < 0:
            combo.addItem(name)
        combo.setCurrentText(name)


class NoteFields(QWidget):
    def __init__(self, prompt_hint):
        super().__init__()
        self.prompt_hint = prompt_hint
        layout = QVBoxLayout(self)
        self.note_type = QComboBox()
        form = QFormLayout()
        form.addRow("Note type", self.note_type)
        self.fields = {}
        for key, label in (
            ("word_field", "Word  {word}"),
            ("sentence_field", "Sentence  {sentence}"),
            ("explanation_field", "Explanation output"),
            ("explanation_audio_field", "Audio output"),
        ):
            self.fields[key] = QComboBox()
            form.addRow(label, self.fields[key])
        layout.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(QLabel("<b>Additional prompt inputs</b>"))
        row.addStretch()
        self.add_button = QPushButton("Add field")
        row.addWidget(self.add_button)
        layout.addLayout(row)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Placeholder name", "Note field", ""])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.verticalHeader().hide()
        self.table.setMinimumHeight(105)
        layout.addWidget(self.table, 1)
        label = QLabel("For example, name an input context and use {context} in your prompt.")
        label.setWordWrap(True)
        layout.addWidget(label)
        qconnect(self.add_button.clicked, lambda: self.add_field())
        qconnect(self.note_type.currentTextChanged, self.change_type)

    def change_type(self):
        fields = get_fields_for_note_type(self.note_type.currentText())
        combos = list(self.fields.values()) + [self.table.cellWidget(i, 1) for i in range(self.table.rowCount())]
        for index, combo in enumerate(combos):
            old = combo.currentText()
            combo.clear()
            if index in (2, 3):
                combo.addItem("")
                combo.setPlaceholderText("Select an output field")
            combo.addItems(fields)
            if old in fields:
                combo.setCurrentText(old)
            elif index < 4:
                preferred = ("word", "sentence", "explanation", "explanationaudio")[index]
                match = next((f for f in fields if f.casefold() == preferred), None)
                if match:
                    combo.setCurrentText(match)
                elif index == 1 and len(fields) > 1:
                    combo.setCurrentIndex(1)

    def add_field(self, alias=None, field=None):
        i = self.table.rowCount()
        self.table.insertRow(i)
        if alias is None:
            used = {self.table.cellWidget(n, 0).text() for n in range(i)}
            number = 3
            while f"field{number}" in used:
                number += 1
            alias = f"field{number}"
        edit = QLineEdit(alias)
        edit.setAccessibleName("Placeholder name")
        combo = QComboBox()
        combo.setAccessibleName("Additional note field")
        combo.addItems(get_fields_for_note_type(self.note_type.currentText()))
        select(combo, field)
        remove = QPushButton("Remove")
        for column, widget in enumerate((edit, combo, remove)):
            self.table.setCellWidget(i, column, widget)
        self.table.resizeRowToContents(i)
        qconnect(edit.textChanged, self.update_hint)
        qconnect(remove.clicked, lambda: self.remove_field(edit))
        self.update_hint()
        if field is None:
            self.table.scrollToBottom()
            edit.setFocus()
            edit.selectAll()

    def remove_field(self, edit):
        for i in range(self.table.rowCount()):
            if self.table.cellWidget(i, 0) is edit:
                self.table.removeRow(i)
                self.update_hint()
                return

    def update_hint(self):
        names = ["word", "sentence"] + [self.table.cellWidget(i, 0).text().strip() for i in range(self.table.rowCount())]
        self.prompt_hint.setText("Prompt inputs    " + "   ".join("{" + name + "}" for name in names if name))

    def load(self, values):
        self.table.setRowCount(0)
        self.note_type.blockSignals(True)
        self.note_type.clear()
        self.note_type.addItems(get_note_types())
        select(self.note_type, values.get("note_type"))
        self.note_type.blockSignals(False)
        for combo in self.fields.values():
            combo.clear()
        self.change_type()
        for key, combo in self.fields.items():
            # Named defaults are useful for a new mapping, but a saved blank
            # output must stay blank when reopening or switching profiles.
            if values.get("note_type") and values.get(key) == "" and key in (
                "explanation_field", "explanation_audio_field"
            ):
                combo.setCurrentIndex(0)
            else:
                select(combo, values.get(key))
        for extra in values.get("extra_fields", []):
            self.add_field(extra["alias"], extra["field"])
        self.update_hint()

    def values(self):
        extras = [
            {"alias": self.table.cellWidget(i, 0).text().strip(), "field": self.table.cellWidget(i, 1).currentText()}
            for i in range(self.table.rowCount())
        ]
        validate_extra_fields(extras)
        return {
            "note_type": self.note_type.currentText(),
            "extra_fields": extras,
            **{key: combo.currentText() for key, combo in self.fields.items()},
        }
