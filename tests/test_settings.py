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
        self.meta["human_version"] = "3.1.0-beta.4"
        self.assertEqual(self.config.installed_version(), "3.1.0-beta.4")
        self.manager.addonMeta.assert_called_with(PACKAGE)

    def test_saved_channel_agrees_with_updater_and_survives_reopen(self):
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "stable")
        self.config.CONFIG["update_channel"] = "beta"
        self.config.save_config()
        self.manager.writeConfig.assert_called_once_with(PACKAGE, self.config.CONFIG)
        self.assertEqual(saved_channel(self.meta), "beta")
        self.assertEqual(self.meta["config"]["note_type"], "Test")
        self.config.CONFIG["update_channel"] = "stable"
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "beta")
        del self.meta["config"]["update_channel"]
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "stable")
        self.meta["config"]["update_channel"] = "nightly"
        self.config.load_config()
        self.assertEqual(self.config.CONFIG["update_channel"], "stable")
