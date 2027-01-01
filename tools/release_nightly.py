"""Publish an immutable nightly build on request and verify it through the public updater."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from http.client import HTTPException
from pathlib import Path

from alx import updates
from tools import build_addon as builder

ROOT = builder.default_root()
REPO = updates.REPOSITORY


def run(*args: str) -> str:
    return subprocess.check_output(
        args, cwd=ROOT, encoding="utf-8", errors="replace"
    ).strip()


def plan(base: str, version: str) -> bool:
    """Only a new nightly version can enable the main-branch publishing job."""
    if not re.fullmatch("[0-9a-f]{40}", base):
        raise ValueError("Expected a base commit SHA")
    previous = json.loads(run("git", "show", f"{base}:manifest.json"))["version"]
    if "-nightly." not in version:
        return False
    if version == previous:
        if run("git", "diff", "--name-only", base, "HEAD", "--", *builder.RUNTIME_FILES):
            print("::warning::Add-on files changed without a version bump. "
                  "The updater cannot deliver this build. Choose a new nightly version to ship it.",
                  file=sys.stderr)
        return False
    if updates.version_key(version) <= updates.version_key(previous):
        raise ValueError("A nightly must be newer than the previous version")
    return True


def publish(version: str, package: Path) -> None:
    """Create only a missing prerelease. Never replace, retag or promote."""
    if "-nightly." not in version:
        raise ValueError("Only nightly versions can be published by this tool")
    tag = f"v{version}"
    releases = json.loads(run("gh", "release", "list", "--repo", REPO, "--limit", "100",
                              "--json", "tagName,isDraft,isPrerelease"))
    for item in releases:
        if item["tagName"] == tag:
            if item["isDraft"] or not item["isPrerelease"]:
                raise ValueError(f"{tag} already exists as a draft or stable release")
            print(f"{tag} already exists. Verifying the published package.")
            return
        other = item["tagName"].removeprefix("v")
        if (not item["isDraft"] and updates.VERSION.fullmatch(other)
                and updates.version_key(other) >= updates.version_key(version)):
            raise ValueError(f"A release at or above {version} already exists. Bump the version.")

    # gh release create silently uses an existing tag instead of --target.
    refs = json.loads(run("gh", "api", f"repos/{REPO}/git/matching-refs/tags/{tag}"))
    if any(ref["ref"] == f"refs/tags/{tag}" for ref in refs):
        raise ValueError(f"Tag {tag} already exists without a matching release")
    sha = run("git", "rev-parse", "HEAD")
    if run("gh", "api", f"repos/{REPO}/commits/{sha}", "--jq", ".sha") != sha:
        raise ValueError("Push the tested commit to GitHub first")
    print(run("gh", "release", "create", tag, str(package), "--repo", REPO,
              "--target", sha, "--prerelease", "--latest=false",
              "--title", f"AI Language Explainer {version}",
              "--notes", "Testing build. Choose Nightly in Settings, save, then use "
              "Check for updates and restart Anki after installation.",
              "--generate-notes"))


def verify(version: str, package: Path) -> None:
    """Allow GitHub's public release feed to refresh after an upload."""
    for delay in (0, 5, 15, 20, 25):
        if delay:
            time.sleep(delay)
        entries = json.loads(updates._fetch(updates.RELEASES))
        if not isinstance(entries, list):
            raise ValueError("Invalid public GitHub release feed")
        target = next((r for r in entries if r.get("tag_name") == f"v{version}"), None)
        if target and (target.get("draft") or not target.get("prerelease")):
            raise ValueError("Expected a published GitHub prerelease")
        offer = updates.select_release(entries, "0.0.0", "nightly")
        if offer and updates.version_key(offer.version) > updates.version_key(version):
            raise ValueError(f"The Nightly updater already offers a newer version ({offer.version})")
        if target and offer and offer.version == version:
            break
    else:
        raise ValueError(f"Nightly updater cannot see v{version} with a valid asset and digest")

    if updates.select_release([target], "0.0.0", "stable") is not None:
        raise ValueError("Nightly leaked into the Stable update channel")
    # download() validates GitHub's digest, archive safety and fork identity.
    # Compression can vary between the publisher and CI. Compare actual files.
    with zipfile.ZipFile(updates.download(offer)) as remote, zipfile.ZipFile(package) as local:
        if (sorted(remote.namelist()) != sorted(local.namelist())
                or any(remote.read(name) != local.read(name) for name in local.namelist())):
            raise ValueError("Published files differ from this build. Use a new nightly version.")
    print(f"Verified Nightly download {offer.digest} at {updates.HOMEPAGE}/releases/tag/v{version}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", metavar="BASE_SHA", help="Report whether CI should publish")
    mode.add_argument("--publish", action="store_true", help="Create a missing nightly before verification")
    args = parser.parse_args()
    version = builder.read_manifest_version(ROOT)
    if args.plan is not None:
        print("new_nightly=" + str(plan(args.plan, version)).lower())
        return
    if "-nightly." not in version:
        raise ValueError("Expected a nightly manifest")
    if args.publish and run("git", "status", "--porcelain"):
        raise ValueError("Commit changes before publishing a nightly")
    with tempfile.TemporaryDirectory() as tmp:
        package = builder.build_addon(ROOT, Path(tmp) / f"{builder.PACKAGE_PREFIX}-{version}.ankiaddon")
        if args.publish:
            publish(version, package)
        verify(version, package)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, HTTPException, zipfile.BadZipFile,
            subprocess.CalledProcessError, builder.BuildError) as exc:
        sys.exit(f"Nightly release failed: {exc}")
