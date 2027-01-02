"""Offline tests of nightly publication policy and end-to-end updater validation."""

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import build_addon, release_nightly as nightly

VERSION = "8.0.0-nightly.4"
SHA = "1" * 40


class NightlyReleaseTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        for name in build_addon.RUNTIME_FILES:
            source = nightly.ROOT / name
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source.read_bytes())
        manifest = root / "manifest.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data.update(version=VERSION, human_version=VERSION)
        manifest.write_text(json.dumps(data), encoding="utf-8")
        self.package = build_addon.build_addon(root)
        self.payload = self.package.read_bytes()
        self.url = f"{nightly.updates.HOMEPAGE}/releases/download/v{VERSION}/{self.package.name}"
        self.release = {
            "tag_name": "v" + VERSION,
            "prerelease": True,
            "draft": False,
            "assets": [{
                "name": self.package.name,
                "browser_download_url": self.url,
                "digest": "sha256:" + hashlib.sha256(self.payload).hexdigest(),
            }],
        }

    def test_plan_only_enables_new_nightlies(self):
        with patch.object(nightly, "run", return_value='{"version":"8.0.0-nightly.3"}'):
            self.assertTrue(nightly.plan(SHA, VERSION))
            self.assertFalse(nightly.plan(SHA, "8.0.0"))
            with self.assertRaisesRegex(ValueError, "newer"):
                nightly.plan(SHA, "8.0.0-nightly.2")
        with patch.object(nightly, "run", return_value='{"version":"8.0.0-beta.9"}'):
            self.assertTrue(nightly.plan(SHA, "8.0.0-nightly.1"))
        with patch.object(nightly, "run", side_effect=[json.dumps({"version": VERSION}), ""]):
            self.assertFalse(nightly.plan(SHA, VERSION))
        with patch.object(nightly, "run", side_effect=[json.dumps({"version": VERSION}), "alx/menu.py"]):
            with contextlib.redirect_stderr(io.StringIO()) as messages:
                self.assertFalse(nightly.plan(SHA, VERSION))
            self.assertIn("::warning::", messages.getvalue())

    def test_create_targets_exact_pushed_commit_as_prerelease_only(self):
        with patch.object(nightly, "run", side_effect=["[]", "[]", SHA, SHA, "published"]) as run:
            nightly.publish(VERSION, self.package)
        args = run.call_args.args
        self.assertEqual(args[:5], ("gh", "release", "create", "v" + VERSION, str(self.package)))
        self.assertEqual(args[args.index("--target") + 1], SHA)
        self.assertEqual(args[args.index("--repo") + 1], nightly.updates.REPOSITORY)
        self.assertIn("--prerelease", args)
        self.assertIn("--latest=false", args)

    def test_existing_nightly_is_verified_without_uploading_again(self):
        existing = {"tagName": "v" + VERSION, "isDraft": False, "isPrerelease": True}
        with patch.object(nightly, "run", return_value=json.dumps([existing])) as run:
            nightly.publish(VERSION, self.package)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[:3], ("gh", "release", "list"))

    def test_refuses_stable_dirty_unpushed_or_reserved_tags(self):
        with patch.object(nightly, "run") as run:
            with self.assertRaisesRegex(ValueError, "Only nightly"):
                nightly.publish("8.0.0", self.package)
            run.assert_not_called()
            run.return_value = " M manifest.json"
            with patch.object(sys, "argv", ["release_nightly", "--publish"]), \
                    patch.object(build_addon, "read_manifest_version", return_value=VERSION):
                with self.assertRaisesRegex(ValueError, "Commit changes"):
                    nightly.main()
        for answers in (
            ["[]", json.dumps([{"ref": "refs/tags/v" + VERSION}])],
            ["[]", "[]", SHA, "another SHA"],
            [json.dumps([{"tagName": "v" + VERSION, "isDraft": True}])],
            [json.dumps([{"tagName": "v" + VERSION, "isDraft": False, "isPrerelease": False}])],
            [json.dumps([{"tagName": "v8.0.0", "isDraft": False}])],
        ):
            with self.subTest(answers=answers), patch.object(nightly, "run", side_effect=answers):
                with self.assertRaises(ValueError):
                    nightly.publish(VERSION, self.package)

    def test_verification_retries_stale_public_feed_and_downloads_through_updater(self):
        replies = [b"[]", json.dumps([self.release]).encode(), self.payload]
        with patch.object(nightly.updates, "_fetch", side_effect=replies) as fetch, \
                patch.object(nightly.time, "sleep") as sleep:
            nightly.verify(VERSION, self.package)
        self.assertEqual([c.args[0] for c in fetch.call_args_list],
                         [nightly.updates.RELEASES, nightly.updates.RELEASES, self.url])
        sleep.assert_called_once()

    def test_invisible_or_wrong_channel_releases_fail(self):
        for entries in ([], [dict(self.release, assets=[])], [dict(self.release, draft=True)],
                        [dict(self.release, prerelease=False)]):
            with self.subTest(entries=entries), patch.object(nightly.time, "sleep"), \
                    patch.object(nightly.updates, "_fetch", return_value=json.dumps(entries).encode()):
                with self.assertRaises(ValueError):
                    nightly.verify(VERSION, self.package)

    def test_wrong_digest_or_published_content_fails(self):
        feed = json.dumps([self.release]).encode()
        with patch.object(nightly.updates, "_fetch", side_effect=[feed, b"corrupt"]):
            with self.assertRaisesRegex(ValueError, "checksum"):
                nightly.verify(VERSION, self.package)
        root = self.package.parent.parent
        (root / "alx/menu.py").write_text("# changed after publishing", encoding="utf-8")
        changed = build_addon.build_addon(root)
        with patch.object(nightly.updates, "_fetch", side_effect=[feed, self.payload]):
            with self.assertRaisesRegex(ValueError, "differ"):
                nightly.verify(VERSION, changed)
