"""Configuration helpers for the AI Language Explainer add-on."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Dict, List

from aqt import mw

from .logging import debug_log
from .profiles import (
    CONFIG_DEFAULTS,
    CREDENTIAL_KEYS,
    apply_key_aliases,
    ensure_profiles,
    prepare_config_for_save,
)
from .updates import normalize_channel


_ADDON_MODULE_NAME: str | None = None


CONFIG: Dict[str, object] = copy.deepcopy(CONFIG_DEFAULTS)


def set_addon_module_name(module_name: str) -> None:
    """Record the root module name so config writes target the correct add-on."""

    global _ADDON_MODULE_NAME
    _ADDON_MODULE_NAME = module_name


def _module_name() -> str:
    if _ADDON_MODULE_NAME:
        return _ADDON_MODULE_NAME
    return __name__.split(".")[0]


def installed_version() -> str:
    """Use Anki's installed version, falling back to the packaged manifest."""
    version = mw.addonManager.addonMeta(_module_name()).get("human_version")
    if isinstance(version, str) and version:
        return version
    try:
        manifest = Path(__file__).resolve().parents[1] / "manifest.json"
        return json.loads(manifest.read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return "Unknown"


def _as_dict(value: object) -> dict:
    return copy.deepcopy(value) if isinstance(value, dict) else {}


def load_config() -> None:
    """Read both Anki stores without mutating disk or retaining stale profiles."""
    manager = mw.addonManager
    # getConfig() can return None when the add-on has no config.json.
    metadata = apply_key_aliases(_as_dict(manager.addonMeta(_module_name()).get("config")))
    user = apply_key_aliases(_as_dict(manager.getConfig(_module_name())))
    merged = copy.deepcopy(CONFIG_DEFAULTS)
    merged.update(metadata)
    for key, value in user.items():
        if key in CREDENTIAL_KEYS and (not isinstance(value, str) or not value.strip()):
            continue
        merged[key] = value

    merged["update_channel"] = normalize_channel(merged.get("update_channel"))
    for key in ("hide_expensive_models", "recommended_only"):
        if not isinstance(merged.get(key), bool):
            merged[key] = CONFIG_DEFAULTS[key]
    ensure_profiles(merged)
    CONFIG.clear()
    CONFIG.update(merged)
    debug_log("Add-on configuration merged")


def save_config() -> None:
    """Persist CONFIG to Anki's add-on manager."""

    prepare_config_for_save(CONFIG)
    mw.addonManager.writeConfig(_module_name(), CONFIG)


def get_note_types() -> List[str]:
    """Return all available note type names (Anki 25+ compatible)."""

    return [model["name"] for model in mw.col.models.all()]


def get_fields_for_note_type(note_type_name: str) -> List[str]:
    """Return the list of fields for a given note type name."""

    for model in mw.col.models.all():
        if model["name"] == note_type_name:
            return [field["name"] for field in model["flds"]]

    return []


__all__ = [
    "CONFIG",
    "set_addon_module_name",
    "installed_version",
    "load_config",
    "save_config",
    "get_note_types",
    "get_fields_for_note_type",
]
