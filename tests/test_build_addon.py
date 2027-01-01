"""Small artifact tests for the deterministic add-on packager."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "tools" / "build_addon.py"


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_addon", BUILDER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("unable to load tools/build_addon.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_addon = _load_builder()


def _write(path: Path, text: str, newline: str = "\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))


def _make_fixture(root: Path, newline: str = "\n") -> None:
    for name in build_addon.RUNTIME_FILES:
        _write(root / name, (ROOT / name).read_text(encoding="utf-8"), newline)
    _write(root / "README.md", "do not pack\n", newline)
    _write(root / "config.json", '{"openai_key": "secret"}\n', newline)
    _write(root / "meta.json", '{"config": {}}\n', newline)
    _write(root / "debug_log.txt", "log\n", newline)
    _write(root / ".env", "OPENAI_KEY=secret\n", newline)
    _write(root / "resources" / "sample-deck.apkg", "sample\n", newline)
    _write(root / "tests" / "test_example.py", "assert True\n", newline)
    _write(root / "alx" / "local.py", "private data")
    _write(root / "alx" / "secrets.py", "KEY = 'nope'\n", newline)
    _write(root / "alx" / "__pycache__" / "updates.cpython-312.pyc", "bytecode\n", newline)


def _archive_names(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        return archive.namelist()


class BuildAddonArtifactTests(unittest.TestCase):
    def test_fixture_archive_contains_only_runtime_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "src"
            output = Path(tmp) / "out.ankiaddon"
            _make_fixture(root)
            built = build_addon.build_addon(root=root, output=output)
            names = _archive_names(built)

            self.assertEqual(names, sorted(build_addon.RUNTIME_FILES))

    def test_missing_runtime_file_fails_the_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_fixture(root)
            (root / "alx" / "reviewer.py").unlink()
            with self.assertRaisesRegex(build_addon.BuildError, "reviewer.py"):
                build_addon.build_addon(root=root)

    def test_line_endings_are_normalized_and_builds_are_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lf_root = Path(tmp) / "lf"
            crlf_root = Path(tmp) / "crlf"
            first = Path(tmp) / "first.ankiaddon"
            second = Path(tmp) / "second.ankiaddon"
            third = Path(tmp) / "third.ankiaddon"
            _make_fixture(lf_root, newline="\n")
            _make_fixture(crlf_root, newline="\r\n")

            build_addon.build_addon(root=lf_root, output=first)
            build_addon.build_addon(root=lf_root, output=second)
            build_addon.build_addon(root=crlf_root, output=third)

            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(first.read_bytes(), third.read_bytes())

            with zipfile.ZipFile(first) as archive:
                self.assertEqual(archive.comment, b"")
                for info in archive.infolist():
                    self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                    payload = archive.read(info.filename)
                    self.assertNotIn(b"\r", payload)

    def test_cli_default_name_uses_manifest_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "src"
            _make_fixture(root)
            result = subprocess.run(
                [
                    sys.executable,
                    str(BUILDER_PATH),
                    "--root",
                    str(root),
                ],
                check=False,
                capture_output=True,
                errors="replace",
                encoding="utf-8",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            version = json.loads((root / "manifest.json").read_text(encoding="utf-8"))["version"]
            expected = root / "dist" / f"ai-language-explainer-{version}.ankiaddon"
            self.assertTrue(expected.is_file())
            self.assertIn(expected.name, result.stdout)
            self.assertNotIn(str(Path.home()), result.stdout)

    def test_repository_runtime_files_are_packaged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "repo.ankiaddon"
            built = build_addon.build_addon(root=ROOT, output=output)
            names = set(_archive_names(built))

            expected = {"__init__.py", "api_handler.py", "manifest.json", "requirements.txt"}
            expected.update(path.relative_to(ROOT).as_posix() for path in (ROOT / "alx").rglob("*.py"))
            self.assertEqual(names, expected)
            with zipfile.ZipFile(built) as archive:
                for name in names:
                    if name.endswith(".py"):
                        compile(archive.read(name), name, "exec")


if __name__ == "__main__":
    unittest.main()
