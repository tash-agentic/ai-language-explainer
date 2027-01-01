"""Offline tests for fork release discovery, integrity and installation consent."""

import hashlib
import io
import json
import sys
import unittest
import zipfile
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alx import updates
from tools.build_addon import RUNTIME_FILES

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))


def entry(version):
    name = f"ai-language-explainer-{version}.ankiaddon"
    return {
        "tag_name": f"v{version}",
        "prerelease": "-beta." in version,
        "assets": [{
            "name": name,
            "browser_download_url": f"{updates.HOMEPAGE}/releases/download/v{version}/{name}",
            "digest": "sha256:" + "a" * 64,
        }],
    }


class ReleaseTests(unittest.TestCase):
    def test_fork_identity(self):
        self.assertEqual(MANIFEST["homepage"], "https://github.com/tash-agentic/ai-language-explainer")
        self.assertEqual(MANIFEST["package"], "tash_ai_language_explainer")
        self.assertEqual(MANIFEST["homepage"], updates.HOMEPAGE)
        self.assertEqual(MANIFEST["package"], updates.PACKAGE)
        self.assertEqual(MANIFEST["version"], MANIFEST["human_version"])
        self.assertEqual(MANIFEST["conflicts"], ["375742312"])

    def test_newest_compatible_release(self):
        releases = [entry("2.2.0-beta.10"), entry("2.2.0-beta.2"), entry("2.1.0")]
        self.assertEqual(updates.select_release(releases, "2.2.0-beta.1").version, "2.2.0-beta.10")
        self.assertIsNone(updates.select_release(releases, "2.1.0"))
        releases.append(entry("2.2.0"))
        self.assertEqual(updates.select_release(releases, "2.2.0-beta.10").version, "2.2.0")
        self.assertIsNone(updates.select_release(releases, "2.2.0"))

    def test_ignore_draft_foreign_or_unverifiable_assets(self):
        foreign = entry("3.0.0")
        foreign["assets"][0]["browser_download_url"] = "https://example.org/other.ankiaddon"
        unsigned = entry("3.1.0")
        unsigned["assets"][0]["digest"] = None
        releases = [foreign, unsigned, dict(entry("4.0.0"), draft=True), entry("bad"), None]
        with patch.object(updates, "_fetch", return_value=json.dumps(releases).encode()) as fetch:
            self.assertIsNone(updates.check_release("2.2.0-beta.1"))
            fetch.assert_called_once_with(
                "https://api.github.com/repos/tash-agentic/ai-language-explainer/releases?per_page=100"
            )

    def package(self, extra=None, **changes):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for name in RUNTIME_FILES:
                if name == "manifest.json":
                    archive.writestr(name, json.dumps(dict(MANIFEST, **changes)))
                else:
                    archive.write(ROOT / name, name)
            if extra:
                archive.writestr(extra, "unexpected")
        return data.getvalue()

    def retrieve(self, data, digest=None):
        release = updates.Release(MANIFEST["version"], "test", digest or "sha256:" + hashlib.sha256(data).hexdigest())
        with patch.object(updates, "_fetch", return_value=data):
            return updates.download(release)

    def test_verified_archive_is_ready_for_anki(self):
        data = self.package()
        self.assertEqual(self.retrieve(data).read(), data)

    def test_reject_wrong_digest_or_package_before_install(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.retrieve(self.package(), "sha256:" + "0" * 64)
        for change in ({"package": "375742312"}, {"version": "9.0.0"}, {"homepage": "wrong"},
                       {"conflicts": ["unrelated"]}, {"extra": "../escape.py"}, {"extra": "meta.json"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.retrieve(self.package(**change))


class UpdateInteractionTests(unittest.TestCase):
    def setUp(self):
        self.meta = {"human_version": "2.2.0-beta.1", "config": {"note_type": "test"}}
        self.manager = Mock()
        self.manager.addonMeta.side_effect = lambda name: self.meta.copy()
        self.manager.writeAddonMeta.side_effect = lambda name, meta: self.meta.update(meta)
        self.manager.install.return_value = SimpleNamespace()
        self.action = Mock()
        self.action.isEnabled.return_value = True
        self.action.setEnabled.side_effect = lambda value: setattr(self.action.isEnabled, "return_value", value)
        self.utils = Mock()
        self.utils.askUser.return_value = False
        hooks = SimpleNamespace(profile_did_open=[])
        mw = SimpleNamespace(addonManager=self.manager, taskman=SimpleNamespace(run_in_background=self.run_task))
        modules = {
            "aqt": SimpleNamespace(gui_hooks=hooks, mw=mw),
            "aqt.qt": SimpleNamespace(QAction=lambda *args: self.action),
            "aqt.addons": SimpleNamespace(InstallOk=SimpleNamespace),
            "aqt.utils": self.utils,
        }
        with patch.dict(sys.modules, modules), patch.object(updates, "__name__", updates.PACKAGE + ".alx.updates"):
            updates.setup_updates(Mock())
        self.auto = hooks.profile_did_open[0]
        self.manual = self.utils.qconnect.call_args.args[1]

    @staticmethod
    def run_task(task, done, uses_collection):
        future = Future()
        try:
            future.set_result(task())
        except OSError as exc:
            future.set_exception(exc)
        done(future)

    def test_decline_suppresses_repeats_and_manual_retry_installs(self):
        release = updates.select_release([entry("2.2.0-beta.2")], "2.2.0-beta.1")
        with patch.object(updates, "check_release", return_value=release) as check, \
                patch.object(updates, "download") as download:
            self.auto()
            self.auto()
            check.assert_called_once()
            self.meta["tash_last_check"] = 0
            self.auto()
            self.utils.askUser.assert_called_once()
            download.assert_not_called()
            self.manager.install.assert_not_called()
            self.utils.askUser.return_value = True
            self.manual()
            download.assert_called_once_with(release)
            self.manager.install.assert_called_once_with(download.return_value)
            self.assertEqual(self.meta["config"], {"note_type": "test"})
            self.assertFalse(self.action.isEnabled())

    def test_offline_start_is_quiet_and_manual_retry_reports_failure(self):
        with patch.object(updates, "check_release", side_effect=OSError):
            self.auto()
            self.utils.showWarning.assert_not_called()
            self.manual()
            self.utils.showWarning.assert_called_once()
            self.manager.install.assert_not_called()

    def test_missing_version_explains_how_to_reinstall_only_on_manual_check(self):
        del self.meta["human_version"]
        with patch.object(updates, "check_release") as check:
            self.auto()
            self.utils.showWarning.assert_not_called()
            self.manual()
            check.assert_not_called()
            self.utils.showWarning.assert_called_once()
            self.assertIn("Install from file", self.utils.showWarning.call_args.args[0])
            self.assertTrue(self.action.isEnabled())

    def test_failed_download_and_installer_rejection_allow_manual_retry(self):
        release = updates.select_release([entry("2.2.0-beta.2")], "2.2.0-beta.1")
        self.utils.askUser.return_value = True
        self.manager.install.side_effect = [object(), SimpleNamespace()]
        with patch.object(updates, "check_release", return_value=release), \
                patch.object(updates, "download", side_effect=[OSError(), b"first", b"second"]):
            self.manual()
            self.manager.install.assert_not_called()
            self.assertTrue(self.action.isEnabled())
            self.manual()
            self.manager.install.assert_called_once_with(b"first")
            self.assertTrue(self.action.isEnabled())
            self.assertEqual(self.utils.showWarning.call_count, 2)
            self.utils.showInfo.assert_not_called()
            self.manual()
            self.manager.install.assert_called_with(b"second")
            self.utils.showInfo.assert_called_once()
            self.assertFalse(self.action.isEnabled())
