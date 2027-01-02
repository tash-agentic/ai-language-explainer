"""Profile-local note mappings with optional named prompt inputs."""

from aqt.qt import QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget
from aqt.utils import qconnect

from ..config import get_fields_for_note_type, get_note_types
from ..prompts import validate_extra_fields
from .settings_layout import choice, form_layout, heading, hint


def select(combo, name):
    # Keep unavailable mappings visible when editing a profile from another collection.
    if name:
        if combo.findText(name) < 0:
            combo.addItem(name)
        combo.setCurrentText(name)


class NoteFields(QWidget):
    def __init__(self, insert_field):
        super().__init__()
        self.insert_field = insert_field
        self.extras = []
        layout = QVBoxLayout(self)
        layout.addWidget(heading("Note type"))
        self.note_type = choice("Note type")
        layout.addWidget(self.note_type)
        self.fields = {}
        for section, labels in (
            ("Prompt inputs", (("word_field", "Word  {word}"), ("sentence_field", "Sentence  {sentence}"))),
            ("Save results to", (("explanation_field", "Explanation"), ("explanation_audio_field", "Audio"))),
        ):
            layout.addWidget(heading(section))
            form = form_layout()
            for key, label in labels:
                self.fields[key] = choice(label)
                form.addRow(label, self.fields[key])
            layout.addLayout(form)
        layout.addWidget(heading("Extra prompt inputs"))
        layout.addWidget(hint("Name an input context, choose its note field, then use {context} in your prompt."))
        self.rows = QVBoxLayout()
        layout.addLayout(self.rows)
        self.add_button = QPushButton("Add field")
        layout.addWidget(self.add_button)
        layout.addStretch()
        qconnect(self.add_button.clicked, lambda: self.add_field())
        qconnect(self.note_type.currentTextChanged, self.change_type)

    def change_type(self):
        fields = get_fields_for_note_type(self.note_type.currentText())
        combos = list(self.fields.values()) + [combo for _, _, combo in self.extras]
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
        if alias is None:
            used = {edit.text() for _, edit, _ in self.extras}
            number = 3
            while f"field{number}" in used:
                number += 1
            alias = f"field{number}"
        row = QWidget()
        layout = QVBoxLayout(row)
        layout.setContentsMargins(0, 5, 0, 5)
        name_row = QHBoxLayout()
        edit = QLineEdit(alias)
        edit.setAccessibleName("Placeholder name")
        edit.setPlaceholderText("Placeholder name")
        name_row.addWidget(edit, 1)
        remove = QPushButton("Remove")
        remove.setAutoDefault(False)
        name_row.addWidget(remove)
        layout.addLayout(name_row)
        combo = choice("Additional note field")
        combo.addItems(get_fields_for_note_type(self.note_type.currentText()))
        select(combo, field)
        layout.addWidget(combo)
        self.rows.addWidget(row)
        entry = (row, edit, combo)
        self.extras.append(entry)
        qconnect(edit.textChanged, self.update_placeholders)
        qconnect(remove.clicked, lambda: self.remove_field(entry))
        if field is None:
            self.update_placeholders()
            edit.setFocus()
            edit.selectAll()

    def remove_field(self, entry):
        self.extras.remove(entry)
        self.rows.removeWidget(entry[0])
        entry[0].hide()
        entry[0].deleteLater()
        self.update_placeholders()

    def update_placeholders(self):
        names = ["word", "sentence"] + [edit.text().strip() for _, edit, _ in self.extras]
        self.insert_field.clear()
        self.insert_field.addItem("Insert field…")
        self.insert_field.addItems(["{" + name + "}" for name in names if name.isidentifier()])

    def load(self, values):
        for row, _, _ in self.extras:
            self.rows.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.extras.clear()
        self.note_type.blockSignals(True)
        self.note_type.clear()
        self.note_type.addItems(get_note_types())
        select(self.note_type, values.get("note_type"))
        self.note_type.blockSignals(False)
        for combo in self.fields.values():
            combo.clear()
        self.change_type()
        for key, combo in self.fields.items():
            if values.get("note_type") and values.get(key) == "" and key in (
                "explanation_field", "explanation_audio_field"
            ):
                combo.setCurrentIndex(0)
            else:
                select(combo, values.get(key))
        for extra in values.get("extra_fields", []):
            self.add_field(extra["alias"], extra["field"])
        self.update_placeholders()

    def values(self):
        extras = [
            {"alias": edit.text().strip(), "field": combo.currentText()}
            for _, edit, combo in self.extras
        ]
        validate_extra_fields(extras)
        return {
            "note_type": self.note_type.currentText(),
            "extra_fields": extras,
            **{key: combo.currentText() for key, combo in self.fields.items()},
        }
