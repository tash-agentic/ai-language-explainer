"""Check public releases of the independent fork and install with Anki's consent UI."""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
import zipfile
from dataclasses import dataclass
from http.client import HTTPException
from urllib.request import Request, urlopen

REPOSITORY = "tash-agentic/ai-language-explainer"
HOMEPAGE = f"https://github.com/{REPOSITORY}"
PACKAGE = "tash_ai_language_explainer"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"
MAX_BYTES = 8 * 1024 * 1024
VERSION = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)(?:-(beta|nightly)\.([0-9]+))?")
CHANNELS = ("stable", "nightly")
_manual_action = None


def manual_update_action():
    """Share one in-flight check and install state with the settings dialog."""
    return _manual_action


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    digest: str


def version_key(version: str) -> tuple[int, ...]:
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError("Unsupported release version")
    major, minor, patch, stage, prerelease = match.groups()
    rank = 2 if stage is None else (1 if stage == "nightly" else 0)
    return int(major), int(minor), int(patch), rank, int(prerelease or 0)


def normalize_channel(channel) -> str:
    if channel == "beta":
        return "nightly"
    return channel if channel in CHANNELS else "stable"


def saved_channel(meta) -> str:
    """Read the saved update channel. Missing or invalid values default to stable."""
    if not isinstance(meta, dict):
        return "stable"
    config = meta.get("config")
    if not isinstance(config, dict):
        return "stable"
    return normalize_channel(config.get("update_channel"))


def select_release(releases: list, installed: str, channel: str = "stable") -> Release | None:
    """Stable follows newer stable releases. Nightly follows newer nightly or stable releases."""
    channel = normalize_channel(channel)
    best = version_key(installed)
    selected = None
    for release in releases:
        if not isinstance(release, dict) or not isinstance(release.get("tag_name"), str):
            continue
        tag = release.get("tag_name", "")
        version = tag.removeprefix("v")
        if release.get("draft") or not VERSION.fullmatch(version):
            continue
        if "-beta." in version:
            continue
        if channel != "nightly" and (release.get("prerelease") or "-nightly." in version):
            continue
        key = version_key(version)
        if key <= best:
            continue
        name = f"ai-language-explainer-{version}.ankiaddon"
        url = f"{HOMEPAGE}/releases/download/{tag}/{name}"
        if not isinstance(release.get("assets"), list):
            continue
        for asset in release["assets"]:
            if not isinstance(asset, dict) or not isinstance(asset.get("digest"), str):
                continue
            digest = asset.get("digest") or ""
            if (asset.get("name") == name and asset.get("browser_download_url") == url
                    and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
                selected = Release(version, url, digest)
                best = key
                break
    return selected


def _fetch(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": PACKAGE})
    with urlopen(request, timeout=15) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Oversized response")
    return data


def check_release(installed: str, channel: str = "stable") -> Release | None:
    releases = json.loads(_fetch(RELEASES))
    if not isinstance(releases, list):
        raise ValueError("Invalid GitHub response")
    return select_release(releases, installed, channel)


def download(release: Release) -> io.BytesIO:
    data = _fetch(release.url)
    if "sha256:" + hashlib.sha256(data).hexdigest() != release.digest:
        raise ValueError("Release checksum mismatch")

    package = io.BytesIO(data)
    with zipfile.ZipFile(package) as archive:
        names = archive.namelist()
        required = {"__init__.py", "manifest.json", "api_handler.py", "requirements.txt",
                    "alx/__init__.py", "alx/updates.py", "alx/menu.py", "alx/reviewer.py"}
        if (len({name.lower() for name in names}) != len(names)
                or not required <= set(names)
                or sum(item.file_size for item in archive.infolist()) > MAX_BYTES):
            raise ValueError("Invalid add-on archive")
        for name in names:
            if name not in {"__init__.py", "api_handler.py", "manifest.json", "requirements.txt"}:
                if not re.fullmatch(r"alx/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.py", name):
                    raise ValueError("Unexpected file in add-on archive")
        manifest = json.loads(archive.read("manifest.json"))
        if (not isinstance(manifest, dict) or manifest.get("package") != PACKAGE
                or manifest.get("homepage") != HOMEPAGE
                or manifest.get("version") != release.version
                or manifest.get("human_version") != release.version
                or manifest.get("conflicts", []) not in ([], ["375742312"])
                or archive.testzip() is not None):
            raise ValueError("Release does not match this fork")
    package.seek(0)
    return package


def setup_updates(menu) -> None:
    """Keep network I/O off the UI thread and installation on Anki's main thread."""
    global _manual_action
    from aqt import gui_hooks, mw
    from aqt.addons import InstallOk
    from aqt.qt import QAction
    from aqt.utils import askUser, qconnect, showInfo, showWarning

    manager = mw.addonManager
    if __name__.split(".")[0] != PACKAGE:
        return  # Never self-update a development checkout or a renamed installation.

    manual = QAction("Check for updates…", mw)
    _manual_action = manual
    menu.addAction(manual)

    def save_state(**values):
        meta = manager.addonMeta(PACKAGE)
        meta.update(values)
        manager.writeAddonMeta(PACKAGE, meta)

    def install_done(future, installed, channel):
        current = manager.addonMeta(PACKAGE)
        if saved_channel(current) != channel or current.get("human_version") != installed:
            manual.setEnabled(True)
            showInfo("The update channel or installed version changed. Check again for updates.")
            return
        try:
            result = manager.install(future.result())
        except (OSError, HTTPException, ValueError, zipfile.BadZipFile, RuntimeError):
            showWarning("Could not download, verify or install the update. Try installing from the fork's Releases page.")
            manual.setEnabled(True)
            return
        if isinstance(result, InstallOk):
            showInfo("AI Language Explainer updated. Restart Anki to load the new version.")
        else:
            manual.setEnabled(True)
            showWarning("Anki could not install the update.")

    def check(automatic=False):
        if not manual.isEnabled():
            return
        meta = manager.addonMeta(PACKAGE)
        channel = saved_channel(meta)
        last_channel = meta.get("tash_last_channel")
        if (automatic and last_channel == channel
                and time.time() - meta.get("tash_last_check", 0) < 86400):
            return
        installed = meta.get("human_version")
        if not installed:
            if not automatic:
                showWarning(
                    "Anki has no installed version for AI Language Explainer. "
                    "Reinstall the fork using Tools > Add-ons > Install from file, then restart Anki."
                )
            return
        manual.setEnabled(False)

        def checked(future):
            manual.setEnabled(True)
            if saved_channel(manager.addonMeta(PACKAGE)) != channel:
                check(automatic=automatic)
                return
            try:
                release = future.result()
            except (OSError, HTTPException, ValueError):
                if not automatic:
                    showWarning("Could not check GitHub releases. Try again later.")
                return
            save_state(tash_last_check=int(time.time()), tash_last_channel=channel)
            if not release:
                if not automatic:
                    showInfo("No newer compatible release was found on GitHub.")
                return
            if automatic and release.version == meta.get("tash_declined"):
                return
            if not askUser(f"Install AI Language Explainer {release.version} from {HOMEPAGE}? "
                           "You will need to restart Anki."):
                save_state(tash_declined=release.version)
                return
            manual.setEnabled(False)
            mw.taskman.run_in_background(
                lambda: download(release),
                lambda result: install_done(result, installed, channel),
                uses_collection=False,
            )

        mw.taskman.run_in_background(lambda: check_release(installed, channel), checked, uses_collection=False)

    qconnect(manual.triggered, lambda: check())
    gui_hooks.profile_did_open.append(lambda: check(automatic=True))
