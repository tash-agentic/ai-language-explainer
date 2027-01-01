"""Settings dialog for configuring the AI Language Explainer add-on."""

from __future__ import annotations

from copy import deepcopy
import os
import requests

from aqt import mw
from aqt.qt import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QSlider,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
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
from ..profiles import profile_values, validate_profile_name
from ..updates import manual_update_action
from .ai_settings import AISettings, ModelPicker, hint
from .note_fields import NoteFields
from ...api_handler import (
    generate_audio as backend_generate_audio,
    check_aivisspeech_running,
    check_voicevox_running,
    get_aivisspeech_voices,
)


class ConfigDialog(QDialog):
    def __init__(self, parent=None):
        super(ConfigDialog, self).__init__(parent)
        self.setWindowTitle("AI Language Explainer Settings")
        self.resize(660, 590)
        self.setup_ui()
        self.load_settings()

    def setup_ui(self):
        main_layout = QVBoxLayout()
        self.setLayout(main_layout)

        self.installed_version_label = QLabel()
        self.installed_version_label.setTextFormat(Qt.TextFormat.PlainText)
        main_layout.addWidget(self.installed_version_label)

        self.tabs = tab_widget = QTabWidget()
        main_layout.addWidget(tab_widget)

        general = QWidget()
        layout = QVBoxLayout(general)
        layout.addWidget(QLabel("<b>Profile</b>"))
        self.profile_combo = QComboBox()
        self.profile_combo.setAccessibleName("Active profile")
        self.profile_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.profile_combo)
        qconnect(self.profile_combo.currentTextChanged, self.switch_profile)
        actions = QHBoxLayout()
        for operation in ("New", "Duplicate", "Rename"):
            button = QPushButton(operation)
            qconnect(button.clicked, lambda checked=False, op=operation: self.edit_profile(op))
            actions.addWidget(button)
        self.delete_button = QPushButton("Delete")
        qconnect(self.delete_button.clicked, self.delete_profile)
        actions.addWidget(self.delete_button)
        layout.addLayout(actions)
        layout.addWidget(hint(
            "Each profile keeps its own fields, model, prompt, voice and review preferences. "
            "Save applies all edits and activates the selected profile. API keys and updates are shared."
        ))
        layout.addSpacing(12)
        layout.addWidget(QLabel("<b>UI Preferences</b>"))
        
        # Checkbox for hiding the button
        self.hide_button_checkbox = QCheckBox("Hide 'Generate explanation' button during review")
        layout.addWidget(self.hide_button_checkbox)

        layout.addWidget(QLabel("<b>Updates</b>"))
        update_channel_layout = QHBoxLayout()
        channel_label = QLabel("Update channel")
        update_channel_layout.addWidget(channel_label)
        self.update_channel_combo = QComboBox()
        channel_label.setBuddy(self.update_channel_combo)
        self.update_channel_combo.addItem("Stable (recommended)", "stable")
        self.update_channel_combo.addItem("Beta", "beta")
        update_channel_layout.addWidget(self.update_channel_combo)
        update_channel_layout.addStretch()
        self.check_button = QPushButton("Check for updates…")
        action = manual_update_action()
        self.check_button.setEnabled(bool(action and action.isEnabled()))
        if action:
            qconnect(action.enabledChanged, self.check_button.setEnabled)
            qconnect(self.check_button.clicked, self.check_updates)
        update_channel_layout.addWidget(self.check_button)
        layout.addLayout(update_channel_layout)

        self.update_channel_warning = QLabel(
            "Beta builds are for testing and development only. They may disrupt reviews. "
            "Choose Stable for everyday use."
        )
        self.update_channel_warning.setWordWrap(True)
        self.update_channel_combo.setAccessibleDescription(self.update_channel_warning.text())
        layout.addWidget(self.update_channel_warning)
        layout.addStretch() # Add stretch
        tab_widget.addTab(general, "General")
        self.prompt_hint = hint("")
        self.prompt_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.prompt_hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.prompt_hint.setMaximumHeight(65)
        self.note_fields = NoteFields(self.prompt_hint)
        tab_widget.addTab(self.note_fields, "Note && Fields")
        self.ai = AISettings()
        self.openai_key = self.ai.keys["openai_key"]
        self.elevenlabs_key_input = self.ai.keys["elevenlabs_key"]
        tab_widget.addTab(self.ai, "AI Preferences")

        self.text_tab = text_gen_tab = QWidget()
        layout = QVBoxLayout(text_gen_tab) # Reuse 'layout' for this tab's content

        layout.addWidget(QLabel("<b>Text Generation</b>"))
        
        # Checkbox for disabling text generation
        self.disable_text_generation_checkbox = QCheckBox("Disable text generation")
        layout.addWidget(self.disable_text_generation_checkbox)
        qconnect(self.disable_text_generation_checkbox.toggled, self.update_text_generation_panels)
        
        # Create a container widget for the text generation settings
        self.text_generation_settings_widget = QWidget()
        text_gen_layout = QVBoxLayout(self.text_generation_settings_widget)
        text_gen_layout.setContentsMargins(0, 0, 0, 0)
        
        self.picker = ModelPicker(self.ai)
        text_gen_layout.addWidget(self.picker)
        text_gen_layout.addWidget(QLabel("<b>Prompt</b>"))
        text_gen_layout.addWidget(self.prompt_hint)
        self.gpt_prompt_input = QTextEdit()
        self.gpt_prompt_input.setMinimumHeight(150)
        text_gen_layout.addWidget(self.gpt_prompt_input)
        
        layout.addWidget(self.text_generation_settings_widget)
        tab_widget.addTab(text_gen_tab, "Text Generation")

        # TTS Generation
        tts_gen_tab = QWidget()
        layout = QVBoxLayout(tts_gen_tab) # Reuse 'layout' for this tab's content

        layout.addWidget(QLabel("<b>TTS Generation</b>"))
        
        # Checkbox for disabling audio generation
        self.disable_audio_checkbox = QCheckBox("Disable audio generation")
        layout.addWidget(self.disable_audio_checkbox)
        qconnect(self.disable_audio_checkbox.toggled, self.update_tts_panels)
        
        # Create a container widget for the engine selection
        self.engine_selection_widget = QWidget()
        engine_layout_container = QHBoxLayout(self.engine_selection_widget) # Renamed to avoid conflict
        engine_layout_container.setContentsMargins(0, 0, 0, 0) # Remove extra margins
        engine_layout_container.addWidget(QLabel("Engine:"))
        self.tts_engine_combo = QComboBox()
        self.tts_engine_combo.addItems(["VoiceVox", "ElevenLabs", "OpenAI TTS", "AivisSpeech"])
        qconnect(self.tts_engine_combo.currentIndexChanged, self.update_tts_panels)
        engine_layout_container.addWidget(self.tts_engine_combo)
        layout.addWidget(self.engine_selection_widget) # Add the container widget

        # VoiceVox subpanel
        self.panel_voicevox = QWidget()
        pv = QVBoxLayout(self.panel_voicevox)
        pv.setContentsMargins(0,0,0,0)
        self.voicevox_test_btn = QPushButton("Test VoiceVox Connection")
        qconnect(self.voicevox_test_btn.clicked, self.test_voicevox_connection)
        pv.addWidget(self.voicevox_test_btn)

        # Load Available Voices for VoiceVox
        self.voicevox_load_voices_btn = QPushButton("Load Available Voices")
        qconnect(self.voicevox_load_voices_btn.clicked, self.load_voicevox_voices_ui)
        pv.addWidget(self.voicevox_load_voices_btn)

        # Voices Table for VoiceVox
        self.voicevox_voices_table = QTableWidget()
        self.voicevox_voices_table.setColumnCount(4)
        self.voicevox_voices_table.setHorizontalHeaderLabels(["Speaker", "Style", "Play Sample", "Use as Default"])
        self.voicevox_voices_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.voicevox_voices_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.voicevox_voices_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.voicevox_voices_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.voicevox_voices_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        pv.addWidget(self.voicevox_voices_table)

        layout.addWidget(self.panel_voicevox)

        # ElevenLabs subpanel
        self.panel_elevenlabs = QWidget()
        pel = QVBoxLayout(self.panel_elevenlabs)
        pel.setContentsMargins(0,0,0,0)
        eleven_key_layout = QHBoxLayout()
        eleven_key_layout.addWidget(QLabel("Manage the ElevenLabs key in AI Preferences."))
        self.elevenlabs_validate_btn = QPushButton("Validate Key")
        qconnect(self.elevenlabs_validate_btn.clicked, self.validate_elevenlabs_key)
        eleven_key_layout.addWidget(self.elevenlabs_validate_btn)
        pel.addLayout(eleven_key_layout)

        elevenlabs_instructions = QLabel(
            "Create or manage your key at "
            "<a href=\"https://elevenlabs.io/app/developers/api-keys\">https://elevenlabs.io/app/developers/api-keys</a>. "
            "Ensure the key grants access to the text-to-speech endpoint and read access to the voices endpoint."
        )
        elevenlabs_instructions.setWordWrap(True)
        elevenlabs_instructions.setOpenExternalLinks(True)
        elevenlabs_instructions.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        pel.addWidget(elevenlabs_instructions)
        # Free-form Voice ID input
        voice_id_layout = QHBoxLayout()
        voice_id_layout.addWidget(QLabel("Voice ID:"))
        self.elevenlabs_voice_id_input = QLineEdit()
        voice_id_layout.addWidget(self.elevenlabs_voice_id_input)
        pel.addLayout(voice_id_layout)
        layout.addWidget(self.panel_elevenlabs)

        # OpenAI TTS subpanel
        self.panel_openai_tts = QWidget()
        poi = QVBoxLayout(self.panel_openai_tts)
        poi.setContentsMargins(0,0,0,0)
        
        # Voice selection row
        openai_tts_layout = QHBoxLayout()
        openai_tts_layout.addWidget(QLabel("OpenAI TTS Voice:"))
        self.openai_tts_combo = QComboBox()
        self.openai_tts_combo.addItems(["alloy","ash","ballad","coral","echo","fable","nova","onyx","sage","shimmer"])
        openai_tts_layout.addWidget(self.openai_tts_combo)
        self.openai_tts_validate_btn = QPushButton("Validate Key")
        qconnect(self.openai_tts_validate_btn.clicked, self.validate_openai_key) # Reconnect OpenAI key validation
        openai_tts_layout.addWidget(self.openai_tts_validate_btn)
        poi.addLayout(openai_tts_layout)
        
        # Speed slider row
        speed_layout = QHBoxLayout()
        speed_layout.addWidget(QLabel("Speed:"))
        self.openai_tts_speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.openai_tts_speed_slider.setMinimum(50)  # 0.5 * 100
        self.openai_tts_speed_slider.setMaximum(300) # 3.0 * 100
        self.openai_tts_speed_slider.setValue(100)   # 1.0 * 100 (default)
        self.openai_tts_speed_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.openai_tts_speed_slider.setTickInterval(50)  # Ticks at 0.5, 1.0, 1.5, 2.0, 2.5, 3.0
        speed_layout.addWidget(self.openai_tts_speed_slider)
        
        # Speed value label
        self.openai_tts_speed_label = QLabel("1.0x")
        self.openai_tts_speed_label.setMinimumWidth(40)
        speed_layout.addWidget(self.openai_tts_speed_label)
        
        # Connect slider to update label
        qconnect(self.openai_tts_speed_slider.valueChanged, self.update_speed_label)
        
        poi.addLayout(speed_layout)
        layout.addWidget(self.panel_openai_tts)

        # AivisSpeech subpanel
        self.panel_aivisspeech = QWidget()
        pas = QVBoxLayout(self.panel_aivisspeech)
        pas.setContentsMargins(0,0,0,0)
        
        # Test Connection Button (kept at the top or bottom for consistency)
        self.aivisspeech_test_btn = QPushButton("Test AivisSpeech Connection")
        qconnect(self.aivisspeech_test_btn.clicked, self.test_aivisspeech_connection)
        pas.addWidget(self.aivisspeech_test_btn)

        # Load Voices Button
        self.aivisspeech_load_voices_btn = QPushButton("Load Available Voices")
        qconnect(self.aivisspeech_load_voices_btn.clicked, self.load_aivisspeech_voices_ui)
        pas.addWidget(self.aivisspeech_load_voices_btn)

        # Voices Table
        self.aivisspeech_voices_table = QTableWidget()
        self.aivisspeech_voices_table.setColumnCount(4) # Speaker, Style, Play, Set Default
        self.aivisspeech_voices_table.setHorizontalHeaderLabels(["Speaker", "Style", "Play Sample", "Use as Default"])
        self.aivisspeech_voices_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.aivisspeech_voices_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.aivisspeech_voices_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.aivisspeech_voices_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.aivisspeech_voices_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.aivisspeech_voices_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers) # Make table read-only
        pas.addWidget(self.aivisspeech_voices_table)
        
        layout.addWidget(self.panel_aivisspeech)

        self.update_tts_panels() # Call once to set initial visibility
        layout.addStretch() # Add stretch
        tab_widget.addTab(tts_gen_tab, "TTS Generation")

        tab_widget.setCurrentIndex(0)

        # Buttons (common to all tabs, so placed outside the tab_widget)
        button_layout = QHBoxLayout()
        save_button = QPushButton("Save")
        cancel_button = QPushButton("Cancel")
        qconnect(save_button.clicked, self.save_and_close)
        qconnect(cancel_button.clicked, self.reject)
        button_layout.addWidget(save_button)
        button_layout.addWidget(cancel_button)
        main_layout.addLayout(button_layout)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def load_settings(self):
        load_config()
        self.installed_version_label.setText(f"Installed version: {installed_version()}")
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
        self.setWindowTitle(f"AI Language Explainer Settings — {name}")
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
        self.aivisspeech_voices_table.setRowCount(0)
        self.voicevox_voices_table.setRowCount(0)
        self.disable_audio_checkbox.setChecked(values["disable_audio"])
        self.hide_button_checkbox.setChecked(values["hide_button"])
        self.disable_text_generation_checkbox.setChecked(values["disable_text_generation"])
        self.update_tts_panels()
        self.update_text_generation_panels()

    def capture_profile(self):
        try:
            fields = self.note_fields.values()
        except ValueError as exc:
            self.tabs.setCurrentWidget(self.note_fields)
            QMessageBox.warning(self, "Check input fields", str(exc))
            return False
        if not self.picker.model.currentText().strip() and not self.disable_text_generation_checkbox.isChecked():
            self.tabs.setCurrentWidget(self.text_tab)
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
        # Show the panel matching the selected TTS engine only
        engine = self.tts_engine_combo.currentText()
        
        # If audio is disabled, hide all TTS panels
        if self.disable_audio_checkbox.isChecked():
            self.panel_voicevox.setVisible(False)
            self.panel_elevenlabs.setVisible(False)
            self.panel_openai_tts.setVisible(False)
            self.panel_aivisspeech.setVisible(False) # Hide AivisSpeech panel
            self.engine_selection_widget.setVisible(False) # Hide engine selection
        else:
            self.engine_selection_widget.setVisible(True) # Show engine selection
            self.panel_voicevox.setVisible(engine == "VoiceVox")
            self.panel_elevenlabs.setVisible(engine == "ElevenLabs")
            self.panel_openai_tts.setVisible(engine == "OpenAI TTS")
            self.panel_aivisspeech.setVisible(engine == "AivisSpeech") # Show/hide AivisSpeech panel
            if engine == "AivisSpeech" and self.panel_aivisspeech.isVisible():
                # Optionally auto-load voices or prompt user
                # For now, user must click "Load Voices"
                pass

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
        self.aivisspeech_voices_table.setRowCount(0) # Clear existing rows

        if voices is None:
            QMessageBox.warning(self, "Load Voices Failed", "Could not retrieve voices from AivisSpeech. Is it running?")
            return
        
        if not voices:
            QMessageBox.information(self, "No Voices Found", "AivisSpeech is running, but no voices were found.")
            return

        self.aivisspeech_voices_table.setRowCount(len(voices))
        for i, voice_info in enumerate(voices):
            speaker_name = voice_info.get('speaker_name', 'N/A')
            style_name = voice_info.get('style_name', 'N/A')
            style_id = voice_info.get('style_id')

            self.aivisspeech_voices_table.setItem(i, 0, QTableWidgetItem(speaker_name))
            self.aivisspeech_voices_table.setItem(i, 1, QTableWidgetItem(style_name))

            play_btn = QPushButton("Play")
            # Store style_id in the button itself or use a lambda with default argument
            play_btn.setProperty("style_id", style_id) 
            qconnect(play_btn.clicked, lambda checked=False, sid=style_id: self.play_aivisspeech_sample_ui(sid))
            self.aivisspeech_voices_table.setCellWidget(i, 2, play_btn)
            
            default_btn = QPushButton("Set Default")
            default_btn.setProperty("style_id", style_id)
            qconnect(default_btn.clicked, lambda checked=False, sid=style_id: self.set_aivisspeech_default_style(sid))
            self.aivisspeech_voices_table.setCellWidget(i, 3, default_btn)

        # Highlight currently selected default voice if it exists
        current_default_id = self.aivisspeech_style_id
        if current_default_id is not None:
            for i in range(self.aivisspeech_voices_table.rowCount()):
                button_widget = self.aivisspeech_voices_table.cellWidget(i, 3)
                if button_widget and button_widget.property("style_id") == current_default_id:
                    self.aivisspeech_voices_table.selectRow(i) # Visually indicate
                    # You might want to change button text or style too
                    break
        debug_log(f"Displayed {len(voices)} AivisSpeech voices in table.")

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

        self.voicevox_voices_table.setRowCount(len(voices))
        for row, (name, style_name, style_id) in enumerate(voices):
            self.voicevox_voices_table.setItem(row, 0, QTableWidgetItem(name))
            self.voicevox_voices_table.setItem(row, 1, QTableWidgetItem(style_name))

            # Play button
            play_btn = QPushButton("Play")
            qconnect(play_btn.clicked, lambda _, sid=style_id: self.play_voicevox_sample_ui(sid))
            self.voicevox_voices_table.setCellWidget(row, 2, play_btn)

            # Set Default button
            default_btn = QPushButton("Set Default")
            default_btn.setProperty("style_id", style_id)
            qconnect(default_btn.clicked, lambda _, sid=style_id: self.set_voicevox_default_style(sid))
            self.voicevox_voices_table.setCellWidget(row, 3, default_btn)

        # Highlight existing default style
        current = self.voicevox_style_id
        if current is not None:
            for r in range(self.voicevox_voices_table.rowCount()):
                btn = self.voicevox_voices_table.cellWidget(r, 3)
                if btn and btn.property("style_id") == current:
                    self.voicevox_voices_table.selectRow(r)
                    break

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
        QMessageBox.information(self, "Default Voice Set", f"AivisSpeech voice style ID {style_id} has been set as the default for new generations.")
        # Re-highlight or update UI
        self.aivisspeech_voices_table.clearSelection()
        for i in range(self.aivisspeech_voices_table.rowCount()):
            button_widget = self.aivisspeech_voices_table.cellWidget(i, 3) # Check the "Set Default" button
            if button_widget and button_widget.property("style_id") == style_id:
                self.aivisspeech_voices_table.selectRow(i)
                # Optionally, change button text to "Current Default" or disable it
                break
        debug_log(f"AivisSpeech default style ID set to: {style_id}")

    def set_voicevox_default_style(self, style_id):
        self.voicevox_style_id = style_id
        QMessageBox.information(self, "Default Style Set",
                                f"VoiceVox style ID {style_id} has been set as the default.")
        self.voicevox_voices_table.clearSelection()
        for i in range(self.voicevox_voices_table.rowCount()):
            btn = self.voicevox_voices_table.cellWidget(i, 3)
            if btn and btn.property("style_id") == style_id:
                self.voicevox_voices_table.selectRow(i)
                break


__all__ = ["ConfigDialog"]
