"""Settings dialog for configuring the AI Language Explainer add-on."""

from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import requests

from aqt.qt import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    Qt,
)
from aqt.utils import qconnect

from ..config import (
    CONFIG,
    installed_version,
    load_config,
    save_config,
)
from ..logging import debug_log
from ..profiles import (
    PROFILE_FILE_EXTENSION,
    load_profile_file,
    profile_values,
    save_profile_file,
    suggested_profile_filename,
    unique_profile_name,
    validate_profile_name,
)
from ..updates import manual_update_action
from .ai_settings import AISettings, ModelPicker
from .settings_layout import SettingsTabs, VoicePicker, apply_style, choice, heading, hint
from .note_fields import NoteFields
from ...api_handler import (
    generate_audio as backend_generate_audio,
    check_aivisspeech_running,
    check_voicevox_running,
    get_aivisspeech_voices,
)

PROFILE_FILE_FILTER = "AI Language Explainer Profiles (*.alx-profile.json *.json);;All Files (*)"


class ConfigDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI Language Explainer")
        self.setup_ui()
        self.load_settings()
        apply_style(self)
        screen = (parent or self).screen().availableGeometry()
        width = min(screen.width(), parent.width()) if parent and parent.isVisible() else screen.width()
        height = min(screen.height(), parent.height()) if parent and parent.isVisible() else screen.height()
        self.resize(min(640, width - 20), min(720, height - 56))

    def setup_ui(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(10, 10, 10, 10)
        main.setSpacing(8)
        header = QHBoxLayout()
        title = QLabel("Settings")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        self.installed_version_label = QLabel()
        self.installed_version_label.setObjectName("version")
        self.installed_version_label.setTextFormat(Qt.TextFormat.PlainText)
        header.addWidget(self.installed_version_label)
        main.addLayout(header)

        self.tabs = SettingsTabs()
        main.addWidget(self.tabs, 1)
        self.tabs.add_page(self.general_page(), "General", "General")
        self.insert_field = choice("Insert a prompt field")
        qconnect(self.insert_field.activated, self.insert_placeholder)
        self.note_fields = NoteFields(self.insert_field)
        self.tabs.add_page(self.note_fields, "Note && Fields", "Fields")
        self.ai = AISettings()
        self.openai_key = self.ai.keys["openai_key"]
        self.elevenlabs_key_input = self.ai.keys["elevenlabs_key"]
        self.tabs.add_page(self.ai, "AI Preferences", "AI")
        self.tabs.add_page(self.text_page(), "Text Generation", "Text")
        self.tabs.add_page(self.audio_page(), "TTS Generation", "Audio")
        self.tabs.setCurrentIndex(0)

        footer = QHBoxLayout()
        cancel = QPushButton("Cancel")
        save = QPushButton("Save")
        save.setObjectName("save")
        qconnect(save.clicked, self.save_and_close)
        qconnect(cancel.clicked, self.reject)
        footer.addWidget(cancel)
        footer.addWidget(save)
        main.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def general_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(heading("Active profile"))
        self.profile_combo = choice("Active profile")
        layout.addWidget(self.profile_combo)
        qconnect(self.profile_combo.currentTextChanged, self.switch_profile)
        actions = QGridLayout()
        for index, operation in enumerate(("New", "Duplicate", "Rename")):
            button = QPushButton(operation)
            qconnect(button.clicked, lambda checked=False, op=operation: self.edit_profile(op))
            actions.addWidget(button, index // 2, index % 2)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("delete")
        qconnect(self.delete_button.clicked, self.delete_profile)
        actions.addWidget(self.delete_button, 1, 1)
        self.import_button = QPushButton("Import…")
        qconnect(self.import_button.clicked, self.import_profile)
        actions.addWidget(self.import_button, 2, 0)
        self.export_button = QPushButton("Export…")
        qconnect(self.export_button.clicked, self.export_profile)
        actions.addWidget(self.export_button, 2, 1)
        layout.addLayout(actions)
        layout.addWidget(hint(
            "Save activates this profile and keeps all edits. Profile files exclude API keys. Keys, model filters and updates are shared."
        ))
        layout.addWidget(heading("UI Preferences"))
        self.hide_button_checkbox = QCheckBox("Hide review button")
        layout.addWidget(self.hide_button_checkbox)
        layout.addWidget(heading("Update channel"))
        self.update_channel_combo = choice("Update channel")
        self.update_channel_combo.addItem("Stable (recommended)", "stable")
        self.update_channel_combo.addItem("Nightly", "nightly")
        layout.addWidget(self.update_channel_combo)
        self.update_channel_warning = hint(
            "Nightly is for testing and may disrupt reviews. Use Stable for everyday study."
        )
        self.update_channel_combo.setAccessibleDescription(self.update_channel_warning.text())
        layout.addWidget(self.update_channel_warning)
        self.check_button = QPushButton("Check for updates…")
        action = manual_update_action()
        self.check_button.setEnabled(bool(action and action.isEnabled()))
        if action:
            qconnect(action.enabledChanged, self.check_button.setEnabled)
            qconnect(self.check_button.clicked, self.check_updates)
        layout.addWidget(self.check_button)
        layout.addStretch()
        return page

    def text_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(heading("Text generation"))
        self.disable_text_generation_checkbox = QCheckBox("Disable text generation")
        layout.addWidget(self.disable_text_generation_checkbox)
        qconnect(self.disable_text_generation_checkbox.toggled, self.update_text_generation_panels)
        self.text_generation_settings_widget = QWidget()
        contents = QVBoxLayout(self.text_generation_settings_widget)
        contents.setContentsMargins(0, 0, 0, 0)
        contents.setSpacing(10)
        self.picker = ModelPicker(self.ai)
        contents.addWidget(self.picker)
        prompt_row = QHBoxLayout()
        prompt_row.addWidget(heading("Prompt"))
        prompt_row.addWidget(self.insert_field, 1)
        contents.addLayout(prompt_row)
        self.gpt_prompt_input = QTextEdit()
        self.gpt_prompt_input.setAcceptRichText(False)
        self.gpt_prompt_input.setAccessibleName("Explanation prompt")
        self.gpt_prompt_input.setMinimumHeight(170)
        contents.addWidget(self.gpt_prompt_input, 1)
        layout.addWidget(self.text_generation_settings_widget, 1)
        return page

    def insert_placeholder(self, index):
        if index > 0:
            self.gpt_prompt_input.insertPlainText(self.insert_field.itemText(index))
            self.insert_field.setCurrentIndex(0)
            self.gpt_prompt_input.setFocus()

    def audio_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(heading("Speech"))
        self.disable_audio_checkbox = QCheckBox("Disable audio generation")
        layout.addWidget(self.disable_audio_checkbox)
        qconnect(self.disable_audio_checkbox.toggled, self.update_tts_panels)
        self.tts_engine_combo = choice("Speech engine")
        self.tts_engine_combo.addItems(["VoiceVox", "ElevenLabs", "OpenAI TTS", "AivisSpeech"])
        qconnect(self.tts_engine_combo.currentIndexChanged, self.update_tts_panels)
        layout.addWidget(self.tts_engine_combo)

        self.voicevox_picker = VoicePicker(self.play_voicevox_sample_ui, self.set_voicevox_default_style)
        self.aivisspeech_picker = VoicePicker(self.play_aivisspeech_sample_ui, self.set_aivisspeech_default_style)
        self.panels = {}
        for engine, test, load, picker in (
            ("VoiceVox", self.test_voicevox_connection, self.load_voicevox_voices_ui, self.voicevox_picker),
            ("AivisSpeech", self.test_aivisspeech_connection, self.load_aivisspeech_voices_ui, self.aivisspeech_picker),
        ):
            panel = self.panels[engine] = QWidget()
            controls = QVBoxLayout(panel)
            controls.setContentsMargins(0, 0, 0, 0)
            test_button = QPushButton("Test connection")
            qconnect(test_button.clicked, test)
            controls.addWidget(test_button)
            load_button = QPushButton("Load voices")
            qconnect(load_button.clicked, load)
            controls.addWidget(load_button)
            controls.addWidget(picker)
            layout.addWidget(panel)

        panel = self.panels["ElevenLabs"] = QWidget()
        eleven = QVBoxLayout(panel)
        eleven.setContentsMargins(0, 0, 0, 0)
        eleven.addWidget(heading("Voice ID"))
        self.elevenlabs_voice_id_input = QLineEdit()
        self.elevenlabs_voice_id_input.setAccessibleName("ElevenLabs voice ID")
        eleven.addWidget(self.elevenlabs_voice_id_input)
        instructions = hint(
            'Enter your <a href="https://elevenlabs.io/app/developers/api-keys">ElevenLabs key</a> '
            'in AI Preferences. Allow speech generation and read access to voices.'
        )
        instructions.setOpenExternalLinks(True)
        eleven.addWidget(instructions)
        validate = QPushButton("Validate ElevenLabs key")
        qconnect(validate.clicked, self.validate_elevenlabs_key)
        eleven.addWidget(validate)
        layout.addWidget(panel)

        panel = self.panels["OpenAI TTS"] = QWidget()
        speech = QVBoxLayout(panel)
        speech.setContentsMargins(0, 0, 0, 0)
        speech.addWidget(heading("Voice"))
        self.openai_tts_combo = choice("OpenAI voice")
        self.openai_tts_combo.addItems(["alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"])
        speech.addWidget(self.openai_tts_combo)
        speed = QHBoxLayout()
        speed.addWidget(QLabel("Speed"))
        self.openai_tts_speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.openai_tts_speed_slider.setAccessibleName("Speech speed")
        self.openai_tts_speed_slider.setRange(50, 300)
        self.openai_tts_speed_slider.setValue(100)
        self.openai_tts_speed_slider.setMinimumHeight(40)
        self.openai_tts_speed_label = QLabel("1.0x")
        qconnect(self.openai_tts_speed_slider.valueChanged, self.update_speed_label)
        speed.addWidget(self.openai_tts_speed_slider)
        speed.addWidget(self.openai_tts_speed_label)
        speech.addLayout(speed)
        validate = QPushButton("Validate OpenAI key")
        qconnect(validate.clicked, self.validate_openai_key)
        speech.addWidget(validate)
        layout.addWidget(panel)
        layout.addStretch()
        return page

    def load_settings(self):
        load_config()
        self.installed_version_label.setText(f"Version {installed_version()}")
        self.ai.load(CONFIG)
        self.update_channel_combo.setCurrentIndex(self.update_channel_combo.findData(CONFIG["update_channel"]))
        self.profiles = deepcopy(CONFIG["profiles"])
        self.show_profile(CONFIG["active_profile"])

    def show_profile(self, name):
        self.active = name
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(list(self.profiles))
        self.profile_combo.setCurrentText(name)
        self.profile_combo.blockSignals(False)
        self.delete_button.setEnabled(len(self.profiles) > 1)
        values = self.profiles[name]
        self.note_fields.load(values)
        self.picker.load(values)
        self.gpt_prompt_input.setPlainText(values["gpt_prompt"])
        self.tts_engine_combo.setCurrentText(values["tts_engine"])
        self.elevenlabs_voice_id_input.setText(values["elevenlabs_voice_id"])
        self.openai_tts_combo.setCurrentText(values["openai_tts_voice"])
        self.openai_tts_speed_slider.setValue(round(values["openai_tts_speed"] * 100))
        self.update_speed_label()
        self.aivisspeech_style_id = values["aivisspeech_style_id"]
        self.voicevox_style_id = values["voicevox_style_id"]
        self.aivisspeech_picker.hide()
        self.voicevox_picker.hide()
        self.disable_audio_checkbox.setChecked(values["disable_audio"])
        self.hide_button_checkbox.setChecked(values["hide_button"])
        self.disable_text_generation_checkbox.setChecked(values["disable_text_generation"])
        self.update_tts_panels()
        self.update_text_generation_panels()

    def capture_profile(self):
        try:
            fields = self.note_fields.values()
        except ValueError as exc:
            self.tabs.setCurrentIndex(1)
            QMessageBox.warning(self, "Check input fields", str(exc))
            return False
        if not self.picker.model.currentText().strip() and not self.disable_text_generation_checkbox.isChecked():
            self.tabs.setCurrentIndex(3)
            QMessageBox.warning(self, "Missing model", "Choose a model or type its ID.")
            return False
        self.profiles[self.active].update({
            **fields,
            **self.picker.values(),
            "gpt_prompt": self.gpt_prompt_input.toPlainText(),
            "tts_engine": self.tts_engine_combo.currentText(),
            "elevenlabs_voice_id": self.elevenlabs_voice_id_input.text(),
            "openai_tts_voice": self.openai_tts_combo.currentText(),
            "openai_tts_speed": self.openai_tts_speed_slider.value() / 100.0,
            "aivisspeech_style_id": self.aivisspeech_style_id,
            "voicevox_style_id": self.voicevox_style_id,
            "disable_audio": self.disable_audio_checkbox.isChecked(),
            "hide_button": self.hide_button_checkbox.isChecked(),
            "disable_text_generation": self.disable_text_generation_checkbox.isChecked(),
        })
        return True

    def switch_profile(self, name):
        if name == self.active:
            return
        if self.capture_profile():
            self.show_profile(name)
        else:
            self.profile_combo.setCurrentText(self.active)

    def edit_profile(self, operation):
        if not self.capture_profile():
            return
        initial = self.active if operation == "Rename" else ""
        name, accepted = QInputDialog.getText(self, operation + " profile", "Profile name", text=initial)
        if not accepted:
            return
        try:
            name = validate_profile_name(
                name, self.profiles, current_name=self.active if operation == "Rename" else None
            )
        except ValueError as error:
            QMessageBox.warning(self, "Profile name", str(error))
            return
        if operation == "Rename":
            self.profiles = {name if n == self.active else n: v for n, v in self.profiles.items()}
        elif operation == "Duplicate":
            self.profiles[name] = deepcopy(self.profiles[self.active])
        else:
            self.profiles[name] = profile_values({})
        self.show_profile(name)

    def delete_profile(self):
        if len(self.profiles) <= 1:
            return
        if QMessageBox.question(self, "Delete profile", f"Delete “{self.active}” when you save?") == QMessageBox.StandardButton.Yes:
            del self.profiles[self.active]
            self.show_profile(next(iter(self.profiles)))

    def export_profile(self):
        if not self.capture_profile():
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export profile", suggested_profile_filename(self.active), PROFILE_FILE_FILTER
        )
        if not path:
            return
        raw_target = Path(path)
        target = raw_target
        if not target.suffix:
            target = target.with_name(target.name + PROFILE_FILE_EXTENSION)
        if target != raw_target and target.exists():
            if (
                QMessageBox.question(
                    self,
                    "Overwrite file",
                    f"“{target.name}” already exists. Replace it?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
        try:
            save_profile_file(target, self.active, self.profiles[self.active])
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Export profile", f"Could not export profile: {error}")
            return
        QMessageBox.information(self, "Profile exported", f"Exported “{self.active}” without API keys.")

    def import_profile(self):
        if not self.capture_profile():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import profile", "", PROFILE_FILE_FILTER)
        if not path:
            return
        try:
            imported_name, imported_values = load_profile_file(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Import profile", str(error))
            return
        existing = next((n for n in self.profiles if n.casefold() == imported_name.casefold()), None)
        if existing is not None:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("Profile already exists")
            box.setText(f"A profile named “{existing}” already exists. Import as a new profile or replace it?")
            as_new_button = box.addButton("Import as new", QMessageBox.ButtonRole.AcceptRole)
            replace_button = box.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
            cancel_button = box.addButton(QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(as_new_button)
            box.exec()
            clicked = box.clickedButton()
            if clicked == replace_button:
                target_name = existing
            elif clicked == as_new_button:
                suggested = unique_profile_name(imported_name, self.profiles)
                chosen, accepted = QInputDialog.getText(self, "Import profile", "Profile name", text=suggested)
                if not accepted:
                    return
                try:
                    target_name = validate_profile_name(chosen, self.profiles)
                except ValueError as error:
                    QMessageBox.warning(self, "Profile name", str(error))
                    return
            else:
                return
        else:
            target_name = imported_name
        self.profiles[target_name] = imported_values
        self.show_profile(target_name)
        QMessageBox.information(
            self, "Profile imported",
            f"Imported “{target_name}”. API keys were not changed. Click Save to keep it.",
        )

    def save_and_close(self):
        if not self.capture_profile():
            return
        changes = self.ai.changes()
        if any(not value and CONFIG.get(key) for key, value in changes.items()):
            if QMessageBox.question(self, "Clear saved credentials",
                    "Clear the API keys you emptied for all profiles?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        CONFIG.update({
            **self.profiles[self.active],
            **changes,
            "profiles": self.profiles,
            "active_profile": self.active,
            "hide_expensive_models": self.ai.hide_expensive.isChecked(),
            "recommended_only": self.ai.recommended.isChecked(),
            "update_channel": self.update_channel_combo.currentData(),
        })
        save_config()
        self.accept()

    def check_updates(self):
        if self.update_channel_combo.currentData() != CONFIG["update_channel"]:
            QMessageBox.information(self, "Unsaved channel", "Save your new update channel before checking for updates.")
            return
        manual_update_action().trigger()

    def update_text_generation_panels(self):
        """Hide/show text generation settings based on disable_text_generation checkbox"""
        # If text generation is disabled, hide all text generation settings
        is_disabled = self.disable_text_generation_checkbox.isChecked()
        self.text_generation_settings_widget.setVisible(not is_disabled)

    def update_speed_label(self):
        """Update the speed label when the slider value changes"""
        speed_value = self.openai_tts_speed_slider.value() / 100.0
        self.openai_tts_speed_label.setText(f"{speed_value:.1f}x")

    def update_tts_panels(self):
        enabled = not self.disable_audio_checkbox.isChecked()
        self.tts_engine_combo.setVisible(enabled)
        for engine, panel in self.panels.items():
            panel.setVisible(enabled and engine == self.tts_engine_combo.currentText())

    def validate_elevenlabs_key(self):
        # Simple key validation for ElevenLabs
        key = self.elevenlabs_key_input.text().strip()
        if not key:
            QMessageBox.warning(self, "Missing Key", "Please enter your ElevenLabs API key.")
            return
        try:
            r = requests.get("https://api.elevenlabs.io/v2/voices", headers={"xi-api-key": key}, timeout=10, allow_redirects=False)
            if r.status_code != 200:
                raise ValueError("Key validation failed")
            QMessageBox.information(self, "Key Valid", "ElevenLabs API key is valid.")
        except (requests.RequestException, ValueError):
            QMessageBox.critical(self, "Validation Failed", "Check the key, permissions and connection.")

    def validate_openai_key(self):
        # Simple check for OpenAI key validity
        key = self.openai_key.text().strip()
        if not key:
            QMessageBox.warning(self, "Missing Key", "Please enter your OpenAI API key.")
            return
        try:
            h = {"Authorization": f"Bearer {key}"}
            r = requests.get("https://api.openai.com/v1/models", headers=h, timeout=10, allow_redirects=False)
            if r.status_code != 200:
                raise ValueError("Key validation failed")
            QMessageBox.information(self, "Key Valid", "OpenAI API key is valid.")
        except (requests.RequestException, ValueError):
            QMessageBox.critical(self, "Validation Failed", "Check the key, permissions and connection.")

    def test_voicevox_connection(self):
        """Test the connection to VOICEVOX and show detailed results"""
        try:
            # Try to connect to VOICEVOX with more detailed diagnostics
            is_running = check_voicevox_running()
            
            if is_running:
                # Try to generate a very small test audio to confirm full functionality
                test_text = "テスト"
                test_result = backend_generate_audio("", test_text, engine_override="VoiceVox", style_id_override=self.voicevox_style_id)
                
                if test_result:
                    # Success! Show confirmation message with path to audio file
                    QMessageBox.information(self, "VOICEVOX Connection Successful", 
                        f"Successfully connected to VOICEVOX and generated test audio.\n\n"
                        f"Audio file: {test_result}\n\n"
                        f"Audio generation should work correctly.")
                else:
                    # Connected but couldn't generate audio
                    QMessageBox.warning(self, "VOICEVOX Partial Connection", 
                        "Connected to VOICEVOX server, but failed to generate test audio.\n\n"
                        "Possible issues:\n"
                        "- VOICEVOX server is running but not responding to synthesis requests\n"
                        "- Permission issues with the media directory\n"
                        "- Audio generation timeout\n\n"
                        "Please check the debug logs for more details.")
            else:
                # Couldn't connect to VOICEVOX
                QMessageBox.critical(self, "VOICEVOX Connection Failed", 
                    "Failed to connect to VOICEVOX server.\n\n"
                    "Please ensure VOICEVOX is running and the API server is enabled.\n\n"
                    "Common issues:\n"
                    "- VOICEVOX application is not started\n"
                    "- API server is disabled in VOICEVOX settings\n"
                    "- VOICEVOX is using a different port (default is 50021)\n"
                    "- Firewall is blocking connections to VOICEVOX\n\n"
                )
        except Exception as e:
            debug_log(f"Error during VOICEVOX connection test: {str(e)}")
            QMessageBox.critical(self, "Test Error", 
                "An error occurred while testing VOICEVOX connection")

    def test_aivisspeech_connection(self):
        """Test the connection to AivisSpeech and show detailed results"""
        try:
            # Directly use the imported function
            is_running = check_aivisspeech_running(base_url="http://127.0.0.1:10101")

            if is_running:
                QMessageBox.information(self, "AivisSpeech Connection Successful", 
                    "Successfully connected to AivisSpeech engine on http://127.0.0.1:10101.")
            else:
                QMessageBox.critical(self, "AivisSpeech Connection Failed", 
                    "Failed to connect to AivisSpeech engine on http://127.0.0.1:10101.\n\n"
                    "Please ensure AivisSpeech Engine is running and accessible.")
        except Exception as e:
            debug_log(f"Error during AivisSpeech connection test: {str(e)}")
            QMessageBox.critical(self, "Test Error", 
                f"An error occurred while testing AivisSpeech connection:\n\n{str(e)}")

    def load_aivisspeech_voices_ui(self):
        debug_log("Attempting to load AivisSpeech voices for UI...")
        voices = get_aivisspeech_voices() # Assumes base_url is default http://127.0.0.1:10101
        self.aivisspeech_picker.hide()

        if voices is None:
            QMessageBox.warning(self, "Load Voices Failed", "Could not retrieve voices from AivisSpeech. Is it running?")
            return
        
        if not voices:
            QMessageBox.information(self, "No Voices Found", "AivisSpeech is running, but no voices were found.")
            return

        self.aivisspeech_picker.populate(
            [(v.get("speaker_name", "Unknown"), v.get("style_name", "Default"), v.get("style_id"))
             for v in voices], self.aivisspeech_style_id
        )

    def play_aivisspeech_sample_ui(self, style_id):
        if style_id is None:
            QMessageBox.warning(self, "Play Sample Error", "No style ID provided for the sample.")
            return

        sample_text = "こんにちは。日本へようこそ。"
        debug_log(f"Playing AivisSpeech sample for style_id {style_id} with text: '{sample_text}'")

        # 1) Ask the TTS routine to save into collection.media
        sound_tag = backend_generate_audio(
            api_key=None,
            text=sample_text,
            engine_override="AivisSpeech",
            style_id_override=style_id,
            save_to_collection_override=True,
        )

        # 2) We expect a string like "[sound:voice_filename.wav]"
        if sound_tag and sound_tag.startswith("[sound:") and sound_tag.endswith("]"):
            filename = sound_tag[7:-1]  # strip off "[" and "]"
            debug_log(f"Sample audio saved to collection.media as: {filename}, playing now.")
            try:
                # 3) Play via Anki's built-in sound player
                from aqt.sound import play
                play(filename)
            except Exception as e:
                QMessageBox.critical(
                    self,
                    "Playback Error",
                    f"Could not play audio sample: {e}"
                )
                debug_log(f"Error playing sample from media folder: {e}")
        else:
            # fallback if generation failed
            QMessageBox.critical(
                self,
                "Sample Generation Failed",
                "Could not generate audio sample from AivisSpeech."
            )
            debug_log("Failed to generate or find audio sample file.")

    def load_voicevox_voices_ui(self):
        debug_log("Loading VoiceVox voices into UI...")
        try:
            response = requests.get("http://127.0.0.1:50021/speakers", timeout=5)
            response.raise_for_status()
            speakers = response.json()
        except Exception as e:
            QMessageBox.warning(self, "Load Voices Failed",
                                f"Could not retrieve voices from VoiceVox: {e}")
            return

        # Build list of (speaker, style, style_id)
        voices = []
        for sp in speakers:
            name = sp.get("name", "Unknown")
            for st in sp.get("styles", []):
                voices.append((name, st.get("name", "Default"), st.get("id")))

        self.voicevox_picker.populate(voices, self.voicevox_style_id)

    def play_voicevox_sample_ui(self, style_id):
        if style_id is None:
            QMessageBox.warning(self, "Play Sample Error", "No VoiceVox style ID provided for the sample.")
            return

        sample_text = "こんにちは。日本へようこそ。"
        debug_log(f"Playing VoiceVox sample for style_id {style_id} with text: '{sample_text}'")
        # Generate and save into collection.media
        result = backend_generate_audio(
            api_key=None,
            text=sample_text,
            engine_override="VoiceVox",
            style_id_override=style_id,
            save_to_collection_override=True
        )
        if result:
            # result may be a sound tag or a direct file path
            if result.startswith("[sound:") and result.endswith("]"):
                filename = result[7:-1]  # strip off the sound tag brackets
            else:
                filename = os.path.basename(result)

            debug_log(f"Sample audio saved as: {filename}, playing now.")
            try:
                from aqt.sound import play
                play(filename)
            except Exception as e:
                QMessageBox.critical(
                    self,
                    "Playback Error",
                    f"Could not play audio sample: {e}"
                )
                debug_log(f"Error playing VoiceVox sample from media folder: {e}")
        else:
            QMessageBox.critical(
                self,
                "Sample Generation Failed",
                "Could not generate audio sample from VoiceVox."
            )
            debug_log("Failed to generate VoiceVox sample.")

    def set_aivisspeech_default_style(self, style_id):
        self.aivisspeech_style_id = style_id
        self.aivisspeech_picker.show_default(style_id)

    def set_voicevox_default_style(self, style_id):
        self.voicevox_style_id = style_id
        self.voicevox_picker.show_default(style_id)


__all__ = ["ConfigDialog"]
