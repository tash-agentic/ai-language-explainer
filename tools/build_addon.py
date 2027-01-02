#!/usr/bin/env python3
"""Build a deterministic Anki add-on package from the repository tree.

Usage:
    python tools/build_addon.py
    python tools/build_addon.py --output path/to/file.ankiaddon
    python tools/build_addon.py --root path/to/addon --output path/to/file.ankiaddon

The archive contains only runtime add-on files. Git is not required.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

RUNTIME_FILES = (
    "__init__.py",
    "api_handler.py",
    "manifest.json",
    "requirements.txt",
    "alx/__init__.py",
    "alx/config.py",
    "alx/dependencies.py",
    "alx/logging.py",
    "alx/menu.py",
    "alx/processing.py",
    "alx/profiles.py",
    "alx/prompts.py",
    "alx/providers.py",
    "alx/models.py",
    "alx/reviewer.py",
    "alx/ui/ai_settings.py",
    "alx/ui/note_fields.py",
    "alx/ui/settings_layout.py",
    "alx/updates.py",
    "alx/ui/__init__.py",
    "alx/ui/bulk_dialog.py",
    "alx/ui/config_dialog.py",
    "alx/ui/error_dialog.py",
)
PACKAGE_PREFIX = "ai-language-explainer"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
ZIP_COMPRESSLEVEL = 9
UNIX_CREATE_SYSTEM = 3
FILE_MODE = 0o644


class BuildError(Exception):
    """Raised when the add-on tree cannot be packaged."""


def default_root() -> Path:
    return Path(__file__).resolve().parent.parent


def default_output_path(root: Path, version: str) -> Path:
    return root / "dist" / f"{PACKAGE_PREFIX}-{version}.ankiaddon"


def normalize_newlines(data: bytes) -> bytes:
    """Return UTF-8 text with LF line endings."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BuildError("package members must be UTF-8 text") from exc
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def read_manifest_version(root: Path) -> str:
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise BuildError("missing required file: manifest.json")
    try:
        payload = json.loads(normalize_newlines(manifest_path.read_bytes()).decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildError("manifest.json is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise BuildError("manifest.json must contain a JSON object")
    version = payload.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-nightly\.[0-9]+)?", version):
        raise BuildError("expected a stable or nightly release version")
    if version != payload.get("human_version"):
        raise BuildError("version and human_version must match")
    if payload.get("package") != "tash_ai_language_explainer":
        raise BuildError("unexpected package ID")
    return version


def collect_members(root: Path) -> list[tuple[str, Path]]:
    """Only include known runtime files, even in a development checkout."""
    members = []
    for name in sorted(RUNTIME_FILES):
        path = root / name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise BuildError(f"missing or unsafe runtime file: {name}")
        members.append((name, path))
    return members


def _zip_info(arcname: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(filename=arcname, date_time=ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = UNIX_CREATE_SYSTEM
    info.external_attr = FILE_MODE << 16
    return info


def build_addon(root: Path | None = None, output: Path | None = None) -> Path:
    """Write a deterministic .ankiaddon and return the output path."""
    root_path = (root or default_root()).resolve()
    version = read_manifest_version(root_path)
    output_path = (output or default_output_path(root_path, version)).resolve()
    members = collect_members(root_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        output_path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=ZIP_COMPRESSLEVEL,
    ) as archive:
        for arcname, source in members:
            archive.writestr(
                _zip_info(arcname),
                normalize_newlines(source.read_bytes()),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=ZIP_COMPRESSLEVEL,
            )
    return output_path


def _display_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a deterministic AI Language Explainer .ankiaddon package."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Add-on source root (default: repository root).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output .ankiaddon path (default: dist/ai-language-explainer-<version>.ankiaddon).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = (args.root or default_root()).resolve()
    try:
        output = build_addon(root=root, output=args.output)
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {_display_path(output, root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
