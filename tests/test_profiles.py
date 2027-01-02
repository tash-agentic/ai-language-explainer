"""Pure profile storage tests with mocked Anki config I/O and no real credentials."""

from __future__ import annotations

import copy
import importlib
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alx.profiles import (
    CONFIG_DEFAULTS,
    CREDENTIAL_KEYS,
    DEFAULT_PROFILE_NAME,
    MAX_EXTRA_FIELDS,
    MAX_PROFILE_FIELD_LENGTH,
    MAX_PROFILE_FILE_BYTES,
    MAX_PROFILE_NAME_LENGTH,
    PROFILE_DEFAULTS,
    PROFILE_EXPORT_FORMAT,
    PROFILE_EXPORT_SCHEMA_VERSION,
    PROFILE_FILE_EXTENSION,
    PROFILE_KEYS,
    SHARED_KEYS,
    apply_active_profile,
    ensure_profiles,
    export_profile_payload,
    load_profile_file,
    parse_profile_text,
    prepare_config_for_save,
    profile_values,
    save_profile_file,
    serialize_profile,
    suggested_profile_filename,
    unique_profile_name,
    validate_profile_name,
)

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_OPENAI = "test-openai-key"
SYNTHETIC_GEMINI = "test-gemini-key"
SYNTHETIC_ANTHROPIC = "test-anthropic-key"
SYNTHETIC_ELEVENLABS = "test-elevenlabs-key"

FULL_PROFILE_VALUES = {
    "note_type": "日本語",
    "word_field": "単語",
    "sentence_field": "例文",
    "explanation_field": "解説",
    "explanation_audio_field": "音声",
    "extra_fields": [{"alias": "context", "field": "Notes"}],
    "text_provider": "gemini",
    "openai_model": "gpt-custom",
    "gemini_model": "gemini-custom",
    "anthropic_model": "claude-custom",
    "openai_reasoning_level": "xhigh",
    "gemini_reasoning_level": "high",
    "anthropic_reasoning_level": "medium",
    "gpt_prompt": "「{word}」を、文脈「{sentence}」と {context} を使って説明して。",
    "disable_text_generation": True,
    "disable_audio": True,
    "hide_button": True,
    "tts_engine": "VoiceVox",
    "elevenlabs_voice_id": "voice-123",
    "openai_tts_voice": "nova",
    "openai_tts_speed": 1.25,
    "aivisspeech_style_id": 7,
    "voicevox_style_id": 3,
}


def _valid_export_document(**overrides):
    payload = export_profile_payload("Japanese", FULL_PROFILE_VALUES)
    payload.update(overrides)
    return payload


class ProfileHelperTests(unittest.TestCase):
    def test_profiles_importable_without_aqt(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.modules['aqt'] = None; import alx.profiles as profiles; "
                "print(profiles.DEFAULT_PROFILE_NAME)",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), DEFAULT_PROFILE_NAME)

    def test_profile_values_returns_whitelist_defaults_and_deep_copy(self):
        extra = [{"alias": "context", "field": "Notes"}]
        source = {
            "note_type": "Japanese",
            "extra_fields": extra,
            "openai_model": "gpt-4.1-mini",
            "openai_key": SYNTHETIC_OPENAI,
            "hide_expensive_models": False,
            "update_channel": "nightly",
            "generate_text": True,
            "unknown": "keep-out",
        }
        values = profile_values(source)

        self.assertEqual(set(values), set(PROFILE_KEYS))
        self.assertEqual(values["note_type"], "Japanese")
        self.assertEqual(values["openai_model"], "gpt-4.1-mini")
        self.assertEqual(values["text_provider"], "openai")
        self.assertEqual(values["gemini_model"], "gemini-3.8-flash")
        self.assertEqual(values["anthropic_model"], "claude-haiku-5-5")
        self.assertEqual(values["gpt_prompt"], CONFIG_DEFAULTS["gpt_prompt"])
        self.assertNotIn("openai_key", values)
        self.assertNotIn("hide_expensive_models", values)
        self.assertNotIn("update_channel", values)
        self.assertNotIn("generate_text", values)
        self.assertNotIn("unknown", values)

        values["extra_fields"][0]["field"] = "Changed"
        values["note_type"] = "Other"
        self.assertEqual(extra[0]["field"], "Notes")
        self.assertEqual(source["note_type"], "Japanese")

    def test_validate_profile_name(self):
        self.assertEqual(validate_profile_name("  Japanese  "), "Japanese")
        self.assertEqual(
            validate_profile_name("Japanese", ["Japanese", "Korean"], current_name="Japanese"),
            "Japanese",
        )
        with self.assertRaises(ValueError):
            validate_profile_name("   ")
        with self.assertRaises(ValueError):
            validate_profile_name("Korean", ["Japanese", "Korean"])
        with self.assertRaises(ValueError):
            validate_profile_name("x" * 81)
        with self.assertRaises(ValueError):
            validate_profile_name("bad\nname")
        with self.assertRaises(ValueError):
            validate_profile_name(None)

    def test_legacy_flat_config_migrates_into_default_profile(self):
        config = {
            "note_type": "Japanese",
            "word_field": "Word",
            "openai_key": SYNTHETIC_OPENAI,
            "elevenlabs_key": SYNTHETIC_ELEVENLABS,
            "openai_model": "gpt-4o",
            "hide_expensive_models": False,
            "update_channel": "nightly",
        }
        ensure_profiles(config)

        self.assertEqual(config["active_profile"], DEFAULT_PROFILE_NAME)
        self.assertEqual(list(config["profiles"]), [DEFAULT_PROFILE_NAME])
        profile = config["profiles"][DEFAULT_PROFILE_NAME]
        self.assertEqual(profile["note_type"], "Japanese")
        self.assertEqual(profile["word_field"], "Word")
        self.assertEqual(profile["openai_model"], "gpt-4o")
        self.assertEqual(config["note_type"], "Japanese")
        self.assertEqual(config["openai_key"], SYNTHETIC_OPENAI)
        self.assertEqual(config["elevenlabs_key"], SYNTHETIC_ELEVENLABS)
        self.assertFalse(config["hide_expensive_models"])
        self.assertEqual(config["update_channel"], "nightly")
        for key in SHARED_KEYS:
            self.assertNotIn(key, profile)

    def test_aliases_apply_to_top_level_and_profiles(self):
        config = {
            "explaination_field": "Meaning",
            "explaination_audio_field": "Audio",
            "elevenlabs_api_key": SYNTHETIC_ELEVENLABS,
            "voicevox_default_speaker_id": 3,
            "profiles": {
                "Legacy": {
                    "explaination_field": "Notes",
                    "voicevox_default_speaker_id": 8,
                }
            },
            "active_profile": "Legacy",
        }
        ensure_profiles(config)

        self.assertEqual(config["explanation_field"], "Notes")
        self.assertEqual(config["explanation_audio_field"], "Audio")
        self.assertEqual(config["elevenlabs_key"], SYNTHETIC_ELEVENLABS)
        self.assertEqual(config["voicevox_style_id"], 8)
        self.assertNotIn("explaination_field", config)
        self.assertNotIn("elevenlabs_api_key", config)
        profile = config["profiles"]["Legacy"]
        self.assertEqual(profile["explanation_field"], "Notes")
        self.assertEqual(profile["voicevox_style_id"], 8)
        self.assertNotIn("explaination_field", profile)

    def test_credentials_are_not_copied_into_profiles_or_overwritten_by_them(self):
        config = {
            "openai_key": SYNTHETIC_OPENAI,
            "gemini_key": SYNTHETIC_GEMINI,
            "anthropic_key": SYNTHETIC_ANTHROPIC,
            "elevenlabs_key": SYNTHETIC_ELEVENLABS,
            "note_type": "Japanese",
            "profiles": {
                "Default": {
                    "note_type": "Japanese",
                    "openai_key": "",
                    "gemini_key": "",
                    "elevenlabs_key": "",
                },
                "Korean": {
                    "note_type": "Korean",
                    "openai_key": "profile-should-not-win",
                },
            },
            "active_profile": "Korean",
        }
        ensure_profiles(config)
        apply_active_profile(config)

        self.assertEqual(config["openai_key"], SYNTHETIC_OPENAI)
        self.assertEqual(config["gemini_key"], SYNTHETIC_GEMINI)
        self.assertEqual(config["anthropic_key"], SYNTHETIC_ANTHROPIC)
        self.assertEqual(config["elevenlabs_key"], SYNTHETIC_ELEVENLABS)
        self.assertEqual(config["note_type"], "Korean")
        for profile in config["profiles"].values():
            for key in CREDENTIAL_KEYS:
                self.assertNotIn(key, profile)

    def test_stray_profile_credentials_cannot_replace_an_empty_shared_key(self):
        config = {
            "openai_key": "",
            "profiles": {
                "Default": {"openai_key": SYNTHETIC_OPENAI, "note_type": "Japanese"}
            },
            "active_profile": "Default",
        }
        ensure_profiles(config)
        self.assertEqual(config["openai_key"], "")
        self.assertNotIn("openai_key", config["profiles"]["Default"])

    def test_prepare_save_snapshots_toplevel_into_active_profile(self):
        config = copy.deepcopy(CONFIG_DEFAULTS)
        ensure_profiles(config)
        config["profiles"]["Korean"] = profile_values({"note_type": "Korean"})
        config["active_profile"] = "Default"
        config["note_type"] = "Japanese"
        config["gpt_prompt"] = "Explain {word}"
        config["openai_key"] = SYNTHETIC_OPENAI
        prepare_config_for_save(config)

        self.assertEqual(config["profiles"]["Default"]["note_type"], "Japanese")
        self.assertEqual(config["profiles"]["Default"]["gpt_prompt"], "Explain {word}")
        self.assertEqual(config["profiles"]["Korean"]["note_type"], "Korean")
        self.assertEqual(config["openai_key"], SYNTHETIC_OPENAI)
        self.assertNotIn("openai_key", config["profiles"]["Default"])


class ConfigProfileLoadTests(unittest.TestCase):
    def setUp(self):
        self.meta = {"config": {}}
        self.stored = None
        manager = Mock()
        manager.addonMeta.return_value = self.meta
        manager.getConfig.side_effect = lambda module: copy.deepcopy(self.stored)
        manager.writeConfig.side_effect = self._write
        self.manager = manager
        self._modules = patch.dict(sys.modules, {
            "aqt": SimpleNamespace(mw=SimpleNamespace(addonManager=manager)),
            "alx.logging": SimpleNamespace(debug_log=Mock()),
        })
        self._modules.start()
        sys.modules.pop("alx.config", None)
        self.config = importlib.import_module("alx.config")
        self.config.set_addon_module_name("tash_ai_language_explainer")

    def tearDown(self):
        self._modules.stop()
        sys.modules.pop("alx.config", None)

    def _write(self, module, values):
        self.stored = copy.deepcopy(values)
        self.meta["config"] = copy.deepcopy(values)

    def test_load_migrates_legacy_config_without_writing(self):
        self.stored = {
            "note_type": "Japanese",
            "word_field": "Word",
            "openai_key": SYNTHETIC_OPENAI,
            "elevenlabs_api_key": SYNTHETIC_ELEVENLABS,
            "explaination_field": "Meaning",
            "openai_model": "gpt-4o-mini",
            "update_channel": "nightly",
        }
        self.config.load_config()

        self.manager.writeConfig.assert_not_called()
        loaded = self.config.CONFIG
        self.assertEqual(loaded["note_type"], "Japanese")
        self.assertEqual(loaded["explanation_field"], "Meaning")
        self.assertEqual(loaded["openai_key"], SYNTHETIC_OPENAI)
        self.assertEqual(loaded["elevenlabs_key"], SYNTHETIC_ELEVENLABS)
        self.assertEqual(loaded["openai_model"], "gpt-4o-mini")
        self.assertEqual(loaded["text_provider"], "openai")
        self.assertEqual(loaded["gemini_key"], "")
        self.assertEqual(loaded["anthropic_key"], "")
        self.assertEqual(loaded["gemini_model"], "gemini-3.8-flash")
        self.assertEqual(loaded["anthropic_model"], "claude-haiku-5-5")
        self.assertEqual(loaded["extra_fields"], [])
        self.assertTrue(loaded["hide_expensive_models"])
        self.assertEqual(loaded["update_channel"], "nightly")
        self.assertEqual(loaded["active_profile"], DEFAULT_PROFILE_NAME)
        self.assertIn(DEFAULT_PROFILE_NAME, loaded["profiles"])
        self.assertEqual(loaded["profiles"][DEFAULT_PROFILE_NAME]["note_type"], "Japanese")
        self.assertNotIn("openai_key", loaded["profiles"][DEFAULT_PROFILE_NAME])
        self.assertIsNone(self.stored.get("profiles"))

    def test_empty_defaults_do_not_erase_legacy_credentials(self):
        self.meta["config"] = {
            "openai_key": "",
            "elevenlabs_key": "",
            "gemini_key": "",
            "anthropic_key": "",
        }
        self.stored = {
            "openai_key": SYNTHETIC_OPENAI,
            "elevenlabs_key": SYNTHETIC_ELEVENLABS,
            "gemini_key": SYNTHETIC_GEMINI,
            "anthropic_key": SYNTHETIC_ANTHROPIC,
        }
        self.config.load_config()

        self.assertEqual(self.config.CONFIG["openai_key"], SYNTHETIC_OPENAI)
        self.assertEqual(self.config.CONFIG["elevenlabs_key"], SYNTHETIC_ELEVENLABS)
        self.assertEqual(self.config.CONFIG["gemini_key"], SYNTHETIC_GEMINI)
        self.assertEqual(self.config.CONFIG["anthropic_key"], SYNTHETIC_ANTHROPIC)

    def test_blank_store_does_not_erase_a_key_in_metadata(self):
        self.meta["config"] = {"openai_key": SYNTHETIC_OPENAI}
        self.stored = {"openai_key": ""}
        self.config.load_config()
        self.config.save_config()
        self.assertEqual(self.stored["openai_key"], SYNTHETIC_OPENAI)
        self.config.CONFIG["openai_key"] = ""
        self.config.save_config()
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["openai_key"], "")

    def test_profile_switch_and_save_keep_shared_credentials(self):
        self.stored = {
            "openai_key": SYNTHETIC_OPENAI,
            "elevenlabs_key": SYNTHETIC_ELEVENLABS,
            "note_type": "Japanese",
            "gpt_prompt": "Japanese prompt {word}",
        }
        self.config.load_config()
        loaded = self.config.CONFIG
        loaded["profiles"]["Korean"] = profile_values({
            "note_type": "Korean",
            "gpt_prompt": "Korean prompt {word}",
        })
        loaded["profiles"]["Korean"]["openai_key"] = ""
        loaded["active_profile"] = "Korean"
        loaded["note_type"] = "Korean"
        loaded["gpt_prompt"] = "Korean prompt {word}"
        self.config.save_config()

        self.manager.writeConfig.assert_called_once()
        saved = self.stored
        self.assertEqual(saved["openai_key"], SYNTHETIC_OPENAI)
        self.assertEqual(saved["elevenlabs_key"], SYNTHETIC_ELEVENLABS)
        self.assertEqual(saved["active_profile"], "Korean")
        self.assertEqual(saved["note_type"], "Korean")
        self.assertEqual(saved["profiles"]["Korean"]["note_type"], "Korean")
        self.assertEqual(saved["profiles"]["Default"]["note_type"], "Japanese")
        self.assertNotIn("openai_key", saved["profiles"]["Korean"])

        loaded["openai_key"] = ""
        loaded["note_type"] = "Japanese"
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["openai_key"], SYNTHETIC_OPENAI)
        self.assertEqual(self.config.CONFIG["note_type"], "Korean")
        self.assertEqual(self.config.CONFIG["gpt_prompt"], "Korean prompt {word}")

    def test_legacy_reload_does_not_keep_stale_in_memory_profiles(self):
        self.stored = {
            "note_type": "Japanese",
            "openai_key": SYNTHETIC_OPENAI,
        }
        self.config.load_config()
        self.config.CONFIG["profiles"]["Korean"] = profile_values({"note_type": "Korean"})
        self.config.CONFIG["active_profile"] = "Korean"
        self.config.CONFIG["note_type"] = "Korean"

        self.config.load_config()
        loaded = self.config.CONFIG
        self.assertEqual(loaded["note_type"], "Japanese")
        self.assertEqual(loaded["active_profile"], DEFAULT_PROFILE_NAME)
        self.assertEqual(list(loaded["profiles"]), [DEFAULT_PROFILE_NAME])
        self.assertEqual(loaded["openai_key"], SYNTHETIC_OPENAI)
        self.manager.writeConfig.assert_not_called()

    def test_existing_update_channel_behavior_survives_profile_migration(self):
        self.meta["config"] = {"note_type": "Test"}
        self.stored = None
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "stable")
        self.assertEqual(self.config.CONFIG["note_type"], "Test")
        self.config.CONFIG["update_channel"] = "nightly"
        self.config.save_config()
        self.config.CONFIG["update_channel"] = "stable"
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "nightly")
        self.assertEqual(self.config.CONFIG["note_type"], "Test")


class ProfileImportExportTests(unittest.TestCase):
    def test_full_round_trip_preserves_all_profile_keys(self):
        self.assertEqual(len(PROFILE_KEYS), 23)
        self.assertEqual(set(FULL_PROFILE_VALUES), set(PROFILE_KEYS))

        payload = export_profile_payload("  Japanese  ", FULL_PROFILE_VALUES)
        self.assertEqual(payload["format"], PROFILE_EXPORT_FORMAT)
        self.assertEqual(payload["schema_version"], PROFILE_EXPORT_SCHEMA_VERSION)
        self.assertEqual(payload["name"], "Japanese")
        self.assertEqual(set(payload["profile"]), set(PROFILE_KEYS))
        self.assertEqual(payload["profile"], profile_values(FULL_PROFILE_VALUES))

        text = serialize_profile("Japanese", FULL_PROFILE_VALUES)
        self.assertTrue(text.endswith("\n"))
        self.assertIn("「{word}」", text)
        parsed = json.loads(text)
        self.assertEqual(parsed["profile"]["gpt_prompt"], FULL_PROFILE_VALUES["gpt_prompt"])

        name, values = parse_profile_text(text)
        self.assertEqual(name, "Japanese")
        self.assertEqual(values, profile_values(FULL_PROFILE_VALUES))
        self.assertEqual(values["extra_fields"], [{"alias": "context", "field": "Notes"}])
        self.assertEqual(values["tts_engine"], "VoiceVox")
        self.assertEqual(values["voicevox_style_id"], 3)
        self.assertEqual(values["aivisspeech_style_id"], 7)
        self.assertEqual(values["openai_tts_voice"], "nova")
        self.assertEqual(values["openai_tts_speed"], 1.25)
        self.assertTrue(values["disable_text_generation"])
        self.assertTrue(values["disable_audio"])
        self.assertTrue(values["hide_button"])

        aivis_values = dict(FULL_PROFILE_VALUES)
        aivis_values["tts_engine"] = "AivisSpeech"
        _, imported = parse_profile_text(serialize_profile("Aivis", aivis_values))
        self.assertEqual(imported["tts_engine"], "AivisSpeech")
        self.assertEqual(imported["aivisspeech_style_id"], 7)

    def test_export_and_import_never_keep_credentials_or_shared_keys(self):
        dirty = {
            **FULL_PROFILE_VALUES,
            "openai_key": SYNTHETIC_OPENAI,
            "gemini_key": SYNTHETIC_GEMINI,
            "anthropic_key": SYNTHETIC_ANTHROPIC,
            "elevenlabs_key": SYNTHETIC_ELEVENLABS,
            "hide_expensive_models": False,
            "recommended_only": False,
            "update_channel": "nightly",
            "unknown": "drop-me",
        }
        payload = export_profile_payload("Japanese", dirty)
        serialized = serialize_profile("Japanese", dirty)
        for key in SHARED_KEYS:
            self.assertNotIn(key, payload["profile"])
            self.assertNotIn(key, serialized)
        self.assertNotIn("unknown", payload["profile"])
        self.assertEqual(set(payload["profile"]), set(PROFILE_KEYS))

        dirty_document = _valid_export_document()
        dirty_document["profile"].update({
            "openai_key": SYNTHETIC_OPENAI,
            "gemini_key": SYNTHETIC_GEMINI,
            "anthropic_key": SYNTHETIC_ANTHROPIC,
            "elevenlabs_key": SYNTHETIC_ELEVENLABS,
            "hide_expensive_models": False,
            "recommended_only": False,
            "update_channel": "nightly",
            "unknown": "drop-me",
        })
        _, imported = parse_profile_text(json.dumps(dirty_document, ensure_ascii=False))
        for key in SHARED_KEYS:
            self.assertNotIn(key, imported)
        self.assertNotIn("unknown", imported)
        self.assertEqual(set(imported), set(PROFILE_KEYS))
        self.assertEqual(imported["note_type"], "日本語")

    def test_parse_rejects_invalid_documents(self):
        with self.assertRaises(ValueError):
            parse_profile_text("{")
        with self.assertRaises(ValueError) as invalid_json:
            parse_profile_text("not json")
        self.assertEqual(str(invalid_json.exception), "Profile file is not valid JSON.")

        with self.assertRaises(ValueError) as non_object:
            parse_profile_text("[]")
        self.assertEqual(str(non_object.exception), "Profile file must contain a JSON object.")

        missing_format = _valid_export_document()
        missing_format.pop("format")
        with self.assertRaises(ValueError) as missing:
            parse_profile_text(json.dumps(missing_format))
        self.assertEqual(
            str(missing.exception),
            "This file is not an AI Language Explainer profile.",
        )

        wrong_format = _valid_export_document(format="other.profile")
        with self.assertRaises(ValueError) as wrong:
            parse_profile_text(json.dumps(wrong_format))
        self.assertEqual(
            str(wrong.exception),
            "This file is not an AI Language Explainer profile.",
        )

        future = _valid_export_document(schema_version=2)
        with self.assertRaises(ValueError) as newer:
            parse_profile_text(json.dumps(future))
        self.assertEqual(
            str(newer.exception),
            "This profile file requires a newer version of AI Language Explainer.",
        )

        boolean_version = _valid_export_document(schema_version=True)
        with self.assertRaises(ValueError):
            parse_profile_text(json.dumps(boolean_version))

        missing_profile = _valid_export_document()
        missing_profile.pop("profile")
        with self.assertRaises(ValueError) as missing_settings:
            parse_profile_text(json.dumps(missing_profile))
        self.assertEqual(
            str(missing_settings.exception),
            "Profile file is missing profile settings.",
        )

        non_dict_profile = _valid_export_document(profile=["not", "a", "dict"])
        with self.assertRaises(ValueError):
            parse_profile_text(json.dumps(non_dict_profile))

        bad_name = _valid_export_document(name="   ")
        with self.assertRaises(ValueError):
            parse_profile_text(json.dumps(bad_name))
        with self.assertRaises(ValueError):
            parse_profile_text(json.dumps(_valid_export_document(name="x" * 81)))
        with self.assertRaises(ValueError):
            parse_profile_text(json.dumps(_valid_export_document(name="bad\nname")))

        with self.assertRaises(ValueError):
            parse_profile_text(None)  # type: ignore[arg-type]
        with self.assertRaises(ValueError) as oversized_text:
            parse_profile_text("x" * (MAX_PROFILE_FILE_BYTES + 1))
        self.assertEqual(str(oversized_text.exception), "Profile file is too large.")

    def test_parse_rejects_invalid_profile_fields(self):
        cases = [
            {"extra_fields": [
                {"alias": "context", "field": "Notes"},
                {"alias": "context", "field": "Hint"},
            ]},
            {"extra_fields": [{"alias": "word", "field": "Notes"}]},
            {"extra_fields": [{"alias": "context", "field": ""}]},
            {"text_provider": "local-llm"},
            {"openai_reasoning_level": ""},
            {"openai_reasoning_level": "turbo"},
            {"gemini_reasoning_level": "HIGH"},
            {"anthropic_reasoning_level": 2},
            {"openai_model": "gpt-4.1", "openai_reasoning_level": "dynamic"},
            {"openai_model": "gpt-6.1-sol", "openai_reasoning_level": "none"},
            {"openai_model": "gpt-6-sol", "openai_reasoning_level": "minimal"},
            {"openai_model": "gpt-5.6", "openai_reasoning_level": "minimal"},
            {"openai_model": "gpt-5.6-terra", "openai_reasoning_level": "minimal"},
            {"openai_model": "gpt-5.6-luna", "openai_reasoning_level": "minimal"},
            {"openai_model": "gpt-6.2-astra", "openai_reasoning_level": "none"},
            {"openai_model": "gpt-5.5-pro", "openai_reasoning_level": "low"},
            {"gemini_model": "gemini-2.5-pro", "gemini_reasoning_level": "off"},
            {"gemini_model": "gemini-3.8-flash", "gemini_reasoning_level": "minimal"},
            {"gemini_model": "gemini-3.1-pro-preview-customtools", "gemini_reasoning_level": "xhigh"},
            {"gemini_model": "gemini-robotics-er-2-preview", "gemini_reasoning_level": "xhigh"},
            {"anthropic_model": "claude-sonnet-5-6", "anthropic_reasoning_level": "off"},
            {"anthropic_model": "claude-sonnet-5-6", "anthropic_reasoning_level": "between_tools"},
            {"anthropic_model": "claude-sonnet-5-5", "anthropic_reasoning_level": "off"},
            {"anthropic_model": "claude-fable-5", "anthropic_reasoning_level": "off"},
            {"anthropic_model": "claude-fable-5-1", "anthropic_reasoning_level": "off"},
            {"anthropic_model": "claude-mythos-5", "anthropic_reasoning_level": "off"},
            {"anthropic_model": "claude-mythos-5-1", "anthropic_reasoning_level": "off"},
            {"anthropic_model": "claude-mythos-preview", "anthropic_reasoning_level": "xhigh"},
            {"anthropic_model": "claude-mythos-preview", "anthropic_reasoning_level": "off"},
            {"tts_engine": "Festival"},
            {"openai_tts_voice": "robot"},
            {"openai_tts_speed": 0.1},
            {"openai_tts_speed": 3.5},
            {"openai_tts_speed": math.nan},
            {"openai_tts_speed": True},
            {"disable_text_generation": "yes"},
            {"disable_audio": 1},
            {"hide_button": "false"},
            {"note_type": 12},
            {"gpt_prompt": ["not", "text"]},
            {"elevenlabs_voice_id": 9},
            {"voicevox_style_id": -1},
            {"voicevox_style_id": True},
            {"aivisspeech_style_id": 1.5},
            {"aivisspeech_style_id": "7"},
        ]
        for override in cases:
            document = _valid_export_document()
            document["profile"] = {**FULL_PROFILE_VALUES, **override}
            with self.subTest(override=override):
                with self.assertRaises(ValueError):
                    parse_profile_text(json.dumps(document, allow_nan=True))

    def test_legacy_aliases_are_imported(self):
        document = _valid_export_document()
        document["profile"] = {
            "explaination_field": "Meaning",
            "explaination_audio_field": "Audio",
            "voicevox_default_speaker_id": 8,
            "note_type": "Japanese",
        }
        name, values = parse_profile_text(json.dumps(document))
        self.assertEqual(name, "Japanese")
        self.assertEqual(values["explanation_field"], "Meaning")
        self.assertEqual(values["explanation_audio_field"], "Audio")
        self.assertEqual(values["voicevox_style_id"], 8)
        self.assertEqual(values["openai_reasoning_level"], "default")
        self.assertEqual(values["gemini_reasoning_level"], "default")
        self.assertEqual(values["anthropic_reasoning_level"], "default")
        self.assertNotIn("explaination_field", values)
        self.assertNotIn("voicevox_default_speaker_id", values)

        exported = export_profile_payload("Legacy", {
            "explaination_field": "Notes",
            "voicevox_default_speaker_id": 4,
            "openai_reasoning_level": "  HIGH ",
            "gemini_reasoning_level": "invalid-level",
            "anthropic_model": "claude-sonnet-5-6",
            "anthropic_reasoning_level": "off",
        })
        self.assertEqual(exported["profile"]["explanation_field"], "Notes")
        self.assertEqual(exported["profile"]["voicevox_style_id"], 4)
        self.assertEqual(exported["profile"]["openai_reasoning_level"], "high")
        self.assertEqual(exported["profile"]["gemini_reasoning_level"], "default")
        self.assertEqual(exported["profile"]["anthropic_reasoning_level"], "default")

        for model_id, level in (
            ("claude-opus-5", "off"),
            ("claude-sonnet-5", "off"),
            ("claude-sonnet-5-5", "between_tools"),
            ("claude-opus-4-5", "high"),
        ):
            with self.subTest(model=model_id, level=level):
                text = serialize_profile("Claude", {
                    "anthropic_model": model_id,
                    "anthropic_reasoning_level": level,
                })
                _, reimported = parse_profile_text(text)
                self.assertEqual(reimported["anthropic_reasoning_level"], level)

    def test_missing_name_falls_back_to_filename_or_imported_profile(self):
        document = _valid_export_document()
        document.pop("name")
        text = json.dumps(document, ensure_ascii=False)

        name, _ = parse_profile_text(text)
        self.assertEqual(name, "Imported Profile")

        name, _ = parse_profile_text(text, fallback_name="From File")
        self.assertEqual(name, "From File")

        name, _ = parse_profile_text(text, fallback_name="   ")
        self.assertEqual(name, "Imported Profile")

        empty_name = _valid_export_document(name="")
        name, _ = parse_profile_text(json.dumps(empty_name), fallback_name="Stem Name")
        self.assertEqual(name, "Stem Name")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"Korean Notes{PROFILE_FILE_EXTENSION}"
            path.write_text(text, encoding="utf-8")
            loaded_name, values = load_profile_file(path)
            self.assertEqual(loaded_name, "Korean Notes")
            self.assertEqual(values["note_type"], "日本語")

            mixed_case = Path(tmp) / "Night Study.ALX-PROFILE.JSON"
            mixed_case.write_text(text, encoding="utf-8")
            loaded_name, _ = load_profile_file(mixed_case)
            self.assertEqual(loaded_name, "Night Study")

            other = Path(tmp) / "plain.json"
            other.write_text(text, encoding="utf-8")
            loaded_name, _ = load_profile_file(other)
            self.assertEqual(loaded_name, "plain")

    def test_unique_profile_name_deduplicates_and_truncates(self):
        self.assertEqual(unique_profile_name("  Japanese  ", ["Korean"]), "Japanese")
        self.assertEqual(
            unique_profile_name("Japanese", ["japanese", "Japanese (2)"]),
            "Japanese (3)",
        )
        long_name = "A" * MAX_PROFILE_NAME_LENGTH
        renamed = unique_profile_name(long_name, [long_name])
        self.assertEqual(renamed, ("A" * (MAX_PROFILE_NAME_LENGTH - 4)) + " (2)")
        self.assertEqual(len(renamed), MAX_PROFILE_NAME_LENGTH)

        spaced = ("B" * 75) + " " + ("C" * 4)
        truncated = unique_profile_name(spaced, [spaced])
        self.assertEqual(truncated, ("B" * 75) + " (2)")
        self.assertLessEqual(len(truncated), MAX_PROFILE_NAME_LENGTH)

        with self.assertRaises(ValueError):
            unique_profile_name("   ", [])

    def test_suggested_profile_filename_sanitizes_names(self):
        self.assertEqual(
            suggested_profile_filename("Japanese / Korean: notes?"),
            f"Japanese-Korean-notes{PROFILE_FILE_EXTENSION}",
        )
        self.assertEqual(
            suggested_profile_filename("CON"),
            f"profile-CON{PROFILE_FILE_EXTENSION}",
        )
        self.assertEqual(
            suggested_profile_filename("nul"),
            f"profile-nul{PROFILE_FILE_EXTENSION}",
        )
        self.assertEqual(
            suggested_profile_filename("COM1"),
            f"profile-COM1{PROFILE_FILE_EXTENSION}",
        )
        self.assertEqual(
            suggested_profile_filename("日本語プロファイル"),
            f"日本語プロファイル{PROFILE_FILE_EXTENSION}",
        )
        self.assertEqual(
            suggested_profile_filename("..."),
            f"profile{PROFILE_FILE_EXTENSION}",
        )
        self.assertEqual(
            suggested_profile_filename("   "),
            f"profile{PROFILE_FILE_EXTENSION}",
        )
        self.assertEqual(
            suggested_profile_filename(""),
            f"profile{PROFILE_FILE_EXTENSION}",
        )
        long_name = "N" * 80
        filename = suggested_profile_filename(long_name)
        self.assertTrue(filename.endswith(PROFILE_FILE_EXTENSION))
        self.assertEqual(filename[: -len(PROFILE_FILE_EXTENSION)], "N" * 64)

    def test_save_and_load_round_trip_in_temp_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / suggested_profile_filename("Japanese")
            saved = save_profile_file(path, "Japanese", FULL_PROFILE_VALUES)
            self.assertEqual(saved, path)
            raw = path.read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            self.assertIn("日本語".encode("utf-8"), raw)

            name, values = load_profile_file(path)
            self.assertEqual(name, "Japanese")
            self.assertEqual(values, profile_values(FULL_PROFILE_VALUES))

            bom_path = Path(tmp) / "bom.alx-profile.json"
            bom_path.write_bytes(b"\xef\xbb\xbf" + raw)
            bom_name, bom_values = load_profile_file(bom_path)
            self.assertEqual(bom_name, "Japanese")
            self.assertEqual(bom_values, profile_values(FULL_PROFILE_VALUES))

            bad_utf8 = Path(tmp) / "broken.alx-profile.json"
            bad_utf8.write_bytes(b"\xff\xfe not utf-8")
            with self.assertRaises(ValueError) as decode_error:
                load_profile_file(bad_utf8)
            self.assertEqual(
                str(decode_error.exception),
                "Profile file must be valid UTF-8 text.",
            )

            oversized = Path(tmp) / "huge.alx-profile.json"
            oversized.write_bytes(b"x" * (MAX_PROFILE_FILE_BYTES + 1))
            with self.assertRaises(ValueError) as too_large:
                load_profile_file(oversized)
            self.assertEqual(str(too_large.exception), "Profile file is too large.")

    def test_export_clamps_non_finite_and_out_of_range_speed(self):
        high = dict(FULL_PROFILE_VALUES)
        high["openai_tts_speed"] = 9.0
        self.assertEqual(
            export_profile_payload("Fast", high)["profile"]["openai_tts_speed"],
            3.0,
        )
        low = dict(FULL_PROFILE_VALUES)
        low["openai_tts_speed"] = 0.1
        self.assertEqual(
            export_profile_payload("Slow", low)["profile"]["openai_tts_speed"],
            0.5,
        )
        nan_speed = dict(FULL_PROFILE_VALUES)
        nan_speed["openai_tts_speed"] = math.nan
        self.assertEqual(
            export_profile_payload("NaN", nan_speed)["profile"]["openai_tts_speed"],
            PROFILE_DEFAULTS["openai_tts_speed"],
        )

    def test_imported_extra_fields_are_stripped(self):
        document = _valid_export_document()
        document["profile"]["extra_fields"] = [
            {"alias": " context ", "field": " Notes "}
        ]
        _, values = parse_profile_text(json.dumps(document, ensure_ascii=False))
        self.assertEqual(values["extra_fields"], [{"alias": "context", "field": "Notes"}])

    def test_export_sanitizes_nested_objects_in_speech_style_ids(self):
        malformed = {
            **FULL_PROFILE_VALUES,
            "voicevox_style_id": {"openai_key": SYNTHETIC_OPENAI, "update_channel": "nightly"},
            "aivisspeech_style_id": ["nested", {"anthropic_key": SYNTHETIC_ANTHROPIC}],
        }
        payload = export_profile_payload("Malformed", malformed)
        serialized = serialize_profile("Malformed", malformed)
        self.assertIsNone(payload["profile"]["voicevox_style_id"])
        self.assertIsNone(payload["profile"]["aivisspeech_style_id"])
        self.assertNotIn(SYNTHETIC_OPENAI, serialized)
        self.assertNotIn(SYNTHETIC_ANTHROPIC, serialized)
        self.assertNotIn("update_channel", serialized)
        _, reimported = parse_profile_text(serialized)
        self.assertIsNone(reimported["voicevox_style_id"])
        self.assertIsNone(reimported["aivisspeech_style_id"])

    def test_export_rejects_oversized_profile_and_preserves_existing_file(self):
        huge = dict(FULL_PROFILE_VALUES)
        huge["gpt_prompt"] = "x" * MAX_PROFILE_FILE_BYTES
        with self.assertRaises(ValueError) as exc:
            serialize_profile("Huge", huge)
        self.assertEqual(str(exc.exception), "Profile is too large to export.")

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / f"existing{PROFILE_FILE_EXTENSION}"
            dest.write_text("original content", encoding="utf-8")
            with self.assertRaises(ValueError):
                save_profile_file(dest, "Huge", huge)
            self.assertEqual(dest.read_text(encoding="utf-8"), "original content")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], [dest.name])

    def test_import_handles_huge_speed_integer_and_deep_nesting_safely(self):
        huge_speed_doc = _valid_export_document()
        huge_speed_doc["profile"]["openai_tts_speed"] = 10 ** 401
        with self.assertRaises(ValueError) as speed_err:
            parse_profile_text(json.dumps(huge_speed_doc))
        self.assertEqual(str(speed_err.exception), "Profile OpenAI speech speed is invalid.")

        # 800-level nested unknown key is discarded without RecursionError.
        nested_unknown = '{"format": "%s", "schema_version": 1, "name": "Nested", "profile": {"note_type": "JP", "unknown": %s}}' % (
            PROFILE_EXPORT_FORMAT,
            "[" * 800 + "1" + "]" * 800,
        )
        name, values = parse_profile_text(nested_unknown)
        self.assertEqual(name, "Nested")
        self.assertEqual(values["note_type"], "JP")

        # Extremely deep JSON exceeding Python's parser recursion limit raises ValueError, not RecursionError.
        too_deep = "[" * 5000 + "1" + "]" * 5000
        with self.assertRaises(ValueError):
            parse_profile_text(too_deep)

    def test_import_rejects_null_for_non_nullable_fields_but_allows_nullable_style_ids(self):
        nullable_doc = _valid_export_document()
        nullable_doc["profile"]["voicevox_style_id"] = None
        nullable_doc["profile"]["aivisspeech_style_id"] = None
        _, values = parse_profile_text(json.dumps(nullable_doc))
        self.assertIsNone(values["voicevox_style_id"])
        self.assertIsNone(values["aivisspeech_style_id"])

        for field in (
            "note_type",
            "gpt_prompt",
            "extra_fields",
            "text_provider",
            "tts_engine",
            "openai_tts_voice",
            "openai_tts_speed",
            "disable_audio",
            "disable_text_generation",
            "hide_button",
        ):
            doc = _valid_export_document()
            doc["profile"][field] = None
            with self.subTest(null_field=field):
                with self.assertRaises(ValueError):
                    parse_profile_text(json.dumps(doc))

    def test_unpaired_surrogates_are_rejected_while_supplementary_unicode_round_trips(self):
        # Escaped lone surrogates in JSON strings must be rejected across all string positions.
        surrogate_cases = [
            '{"format": "%s", "schema_version": 1, "name": "Bad\\ud800Name", "profile": {}}' % PROFILE_EXPORT_FORMAT,
            '{"format": "%s", "schema_version": 1, "name": "Prompt", "profile": {"gpt_prompt": "Hi \\ud800"}}' % PROFILE_EXPORT_FORMAT,
            '{"format": "%s", "schema_version": 1, "name": "Model", "profile": {"openai_model": "gpt-\\udfff"}}' % PROFILE_EXPORT_FORMAT,
            '{"format": "%s", "schema_version": 1, "name": "Extra", "profile": {"extra_fields": [{"alias": "ctx", "field": "Bad\\ud800Field"}]}}' % PROFILE_EXPORT_FORMAT,
        ]
        for raw_json in surrogate_cases:
            with self.subTest(raw_json=raw_json):
                with self.assertRaises(ValueError):
                    parse_profile_text(raw_json)

        # Export also rejects malformed in-memory surrogates with ValueError rather than UnicodeEncodeError.
        bad_profile = dict(FULL_PROFILE_VALUES)
        bad_profile["gpt_prompt"] = "Bad \ud800 prompt"
        with self.assertRaises(ValueError):
            serialize_profile("BadPrompt", bad_profile)

        # Valid supplementary Unicode (emoji, CJK Extension B) and JSON surrogate pairs round-trip cleanly.
        supplementary = dict(FULL_PROFILE_VALUES)
        supplementary["note_type"] = "日本語 🇯🇵 𠮷"
        supplementary["gpt_prompt"] = "Explain {word} 😀 𠮷 in {sentence}"
        supplementary["extra_fields"] = [{"alias": "context", "field": "メモ📝"}]
        serialized = serialize_profile("Study 🇯🇵", supplementary)
        name, parsed = parse_profile_text(serialized)
        self.assertEqual(name, "Study 🇯🇵")
        self.assertEqual(parsed["note_type"], "日本語 🇯🇵 𠮷")
        self.assertEqual(parsed["gpt_prompt"], "Explain {word} 😀 𠮷 in {sentence}")
        self.assertEqual(parsed["extra_fields"], [{"alias": "context", "field": "メモ📝"}])

        # Explicit JSON surrogate pair (\ud83d\ude00 -> 😀) is valid Unicode and must import cleanly.
        pair_json = '{"format": "%s", "schema_version": 1, "name": "Emoji \\ud83d\\ude00", "profile": {"gpt_prompt": "Hi \\ud83d\\ude00"}}' % PROFILE_EXPORT_FORMAT
        pair_name, pair_values = parse_profile_text(pair_json)
        self.assertEqual(pair_name, "Emoji 😀")
        self.assertEqual(pair_values["gpt_prompt"], "Hi 😀")

    def test_extra_fields_count_and_short_field_length_limits(self):
        at_limit = [
            {"alias": f"field_{i}", "field": f"Column_{i}"}
            for i in range(MAX_EXTRA_FIELDS)
        ]
        ok_profile = dict(FULL_PROFILE_VALUES)
        ok_profile["extra_fields"] = at_limit
        serialized = serialize_profile("MaxFields", ok_profile)
        name, parsed = parse_profile_text(serialized)
        self.assertEqual(name, "MaxFields")
        self.assertEqual(len(parsed["extra_fields"]), MAX_EXTRA_FIELDS)

        over_limit = [
            *at_limit,
            {"alias": "field_extra", "field": "Column_extra"},
        ]
        bad_profile = dict(FULL_PROFILE_VALUES)
        bad_profile["extra_fields"] = over_limit
        with self.assertRaises(ValueError):
            serialize_profile("TooMany", bad_profile)
        bad_doc = _valid_export_document()
        bad_doc["profile"]["extra_fields"] = over_limit
        with self.assertRaises(ValueError):
            parse_profile_text(json.dumps(bad_doc))

        # Overlong QLineEdit-backed IDs/fields are rejected to prevent silent Qt truncation.
        for key in ("openai_model", "elevenlabs_voice_id", "note_type"):
            long_doc = _valid_export_document()
            long_doc["profile"][key] = "x" * (MAX_PROFILE_FIELD_LENGTH + 1)
            with self.subTest(overlong_key=key):
                with self.assertRaises(ValueError):
                    parse_profile_text(json.dumps(long_doc))
        long_extra_doc = _valid_export_document()
        long_extra_doc["profile"]["extra_fields"] = [
            {"alias": "context", "field": "x" * (MAX_PROFILE_FIELD_LENGTH + 1)}
        ]
        with self.assertRaises(ValueError):
            parse_profile_text(json.dumps(long_extra_doc))


if __name__ == "__main__":
    unittest.main()
