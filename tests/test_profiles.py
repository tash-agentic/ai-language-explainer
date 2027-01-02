"""Pure profile storage tests with mocked Anki config I/O and no real credentials."""

from __future__ import annotations

import copy
import importlib
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alx.profiles import (
    CONFIG_DEFAULTS,
    CREDENTIAL_KEYS,
    DEFAULT_PROFILE_NAME,
    PROFILE_KEYS,
    SHARED_KEYS,
    apply_active_profile,
    ensure_profiles,
    prepare_config_for_save,
    profile_values,
    validate_profile_name,
)

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_OPENAI = "test-openai-key"
SYNTHETIC_GEMINI = "test-gemini-key"
SYNTHETIC_ANTHROPIC = "test-anthropic-key"
SYNTHETIC_ELEVENLABS = "test-elevenlabs-key"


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


if __name__ == "__main__":
    unittest.main()
