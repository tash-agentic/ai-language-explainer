"""Settings round trips using Anki's metadata layout, without a desktop session."""

import importlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alx.updates import PACKAGE, saved_channel


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.meta = {"config": {"note_type": "Test"}}
        manager = Mock()
        manager.addonMeta.return_value = self.meta
        manager.getConfig.return_value = None
        manager.writeConfig.side_effect = lambda module, values: self.meta.update(config=values.copy())
        self.manager = manager
        with patch.dict(sys.modules, {
            "aqt": SimpleNamespace(mw=SimpleNamespace(addonManager=manager)),
            "alx.logging": SimpleNamespace(debug_log=Mock()),
        }):
            self.config = importlib.import_module("alx.config")
        self.config.set_addon_module_name(PACKAGE)

    def test_installed_version_falls_back_to_packaged_version(self):
        manifest = Path(__file__).resolve().parents[1] / "manifest.json"
        expected = json.loads(manifest.read_text(encoding="utf-8"))["version"]
        self.assertEqual(self.config.installed_version(), expected)
        self.meta["human_version"] = "3.1.0-nightly.4"
        self.assertEqual(self.config.installed_version(), "3.1.0-nightly.4")
        self.manager.addonMeta.assert_called_with(PACKAGE)

    def test_recommendation_preference_is_shared_without_changing_existing_model(self):
        self.meta["config"].update(openai_model="custom-model", hide_expensive_models=False)
        self.config.load_config()
        cfg = self.config.CONFIG
        self.assertTrue(cfg["recommended_only"])
        self.assertFalse(cfg["hide_expensive_models"])
        self.manager.writeConfig.assert_not_called()
        cfg["recommended_only"] = False
        cfg["hide_expensive_models"] = True
        self.config.save_config()
        self.config.load_config()
        self.assertFalse(cfg["recommended_only"])
        self.assertTrue(cfg["hide_expensive_models"])
        self.assertEqual(cfg["openai_model"], "custom-model")
        self.assertNotIn("recommended_only", cfg["profiles"]["Default"])
        self.meta["config"]["recommended_only"] = "invalid"
        self.config.load_config()
        self.assertTrue(cfg["recommended_only"])

    def test_saved_channel_agrees_with_updater_and_survives_reopen(self):
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "stable")
        self.config.CONFIG["update_channel"] = "nightly"
        self.config.save_config()
        self.manager.writeConfig.assert_called_once_with(PACKAGE, self.config.CONFIG)
        self.assertEqual(saved_channel(self.meta), "nightly")
        self.assertEqual(self.meta["config"]["note_type"], "Test")
        self.config.CONFIG["update_channel"] = "stable"
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "nightly")
        del self.meta["config"]["update_channel"]
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "stable")
        self.meta["config"]["update_channel"] = "beta"
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "nightly")
        self.meta["config"]["update_channel"] = "canary"
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "stable")
