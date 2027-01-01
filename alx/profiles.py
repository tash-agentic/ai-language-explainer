"""Settings profiles: allowlists, defaults, migration, and name checks.

This module has no Anki dependency so tests and the settings UI can import it
without loading aqt.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from typing import Any


DEFAULT_PROFILE_NAME = "Default"
MAX_PROFILE_NAME_LENGTH = 80

DEFAULT_GPT_PROMPT = (
    "Please write a short explanation of the word '{word}' using the context of "
    "the original sentence: '{sentence}'. Write an explanation that helps a "
    "Japanese beginner understand the word and how it is used with this context "
    "as an example. Explain it in the same way a native would explain it to a "
    "child. Don't use any English, only use simpler Japanese. Don't write the "
    "furigana for any of the words in brackets after the word. Don't start with "
    "stuff like という言葉を簡単に説明するね, just dive straight into explaining after "
    "starting with the word."
)

KEY_ALIASES = {
    "explaination_field": "explanation_field",
    "explaination_audio_field": "explanation_audio_field",
    "elevenlabs_api_key": "elevenlabs_key",
    "voicevox_default_speaker_id": "voicevox_style_id",
}

CREDENTIAL_KEYS = frozenset({
    "openai_key",
    "gemini_key",
    "anthropic_key",
    "elevenlabs_key",
})

SHARED_KEYS = frozenset({
    *CREDENTIAL_KEYS,
    "hide_expensive_models",
    "recommended_only",
    "update_channel",
})

PROFILE_DEFAULTS: dict[str, Any] = {
    "note_type": "",
    "word_field": "",
    "sentence_field": "",
    "explanation_field": "",
    "explanation_audio_field": "",
    "extra_fields": [],
    "text_provider": "openai",
    "openai_model": "gpt-6-luna",
    "gemini_model": "gemini-3.8-flash",
    "anthropic_model": "claude-haiku-5-5",
    "gpt_prompt": DEFAULT_GPT_PROMPT,
    "disable_text_generation": False,
    "disable_audio": False,
    "hide_button": False,
    "tts_engine": "OpenAI TTS",
    "elevenlabs_voice_id": "",
    "openai_tts_voice": "alloy",
    "openai_tts_speed": 1.0,
    "aivisspeech_style_id": None,
    "voicevox_style_id": None,
}

PROFILE_KEYS = frozenset(PROFILE_DEFAULTS)

SHARED_DEFAULTS: dict[str, Any] = {
    "openai_key": "",
    "gemini_key": "",
    "anthropic_key": "",
    "elevenlabs_key": "",
    "hide_expensive_models": True,
    "recommended_only": True,
    "update_channel": "stable",
}

CONFIG_DEFAULTS: dict[str, Any] = {
    **PROFILE_DEFAULTS,
    **SHARED_DEFAULTS,
    "profiles": {},
    "active_profile": DEFAULT_PROFILE_NAME,
}


def apply_key_aliases(mapping: dict[str, Any], *, recurse_profiles: bool = True) -> dict[str, Any]:
    """Rename legacy keys in place. Canonical keys win when both are present."""

    if not isinstance(mapping, dict):
        return mapping

    for old_key, new_key in KEY_ALIASES.items():
        if old_key not in mapping:
            continue
        if new_key not in mapping:
            mapping[new_key] = mapping.pop(old_key)
        else:
            mapping.pop(old_key, None)

    if recurse_profiles:
        profiles = mapping.get("profiles")
        if isinstance(profiles, dict):
            for profile in profiles.values():
                if isinstance(profile, dict):
                    apply_key_aliases(profile, recurse_profiles=False)
    return mapping


def _copy_extra_fields(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    copied: list[dict[str, Any]] = []
    for item in value:
        if isinstance(item, dict) and all(isinstance(item.get(k), str) for k in ("alias", "field")):
            copied.append({"alias": item["alias"], "field": item["field"]})
    return copied


def _profile_value(key: str, source: Mapping[str, Any]) -> Any:
    default = PROFILE_DEFAULTS[key]
    if key not in source or (source[key] is None and default is not None):
        return copy.deepcopy(default)

    value = source[key]
    if key == "extra_fields":
        return _copy_extra_fields(value)
    if isinstance(default, bool):
        return value if isinstance(value, bool) else default
    if isinstance(default, str):
        if isinstance(value, str) and value:
            return value
        return copy.deepcopy(default)
    if key in {"aivisspeech_style_id", "voicevox_style_id"}:
        return copy.deepcopy(value)
    if key == "openai_tts_speed":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return default
        return float(value)
    return copy.deepcopy(value)


def profile_values(config: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return a deep copy of allowlisted profile keys, filling missing defaults."""

    source: Mapping[str, Any] = config if isinstance(config, Mapping) else {}
    values: dict[str, Any] = {}
    for key in PROFILE_DEFAULTS:
        values[key] = _profile_value(key, source)
    return values


def validate_profile_name(
    name: object,
    existing_names: Iterable[str] | None = None,
    *,
    current_name: str | None = None,
) -> str:
    """Return a stripped profile name, or raise ValueError if it cannot be used."""

    if not isinstance(name, str):
        raise ValueError("Profile name must be text.")
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Profile name cannot be empty.")
    if len(cleaned) > MAX_PROFILE_NAME_LENGTH:
        raise ValueError(
            f"Profile name cannot be longer than {MAX_PROFILE_NAME_LENGTH} characters."
        )
    if any(ord(char) < 32 for char in cleaned):
        raise ValueError("Profile name cannot contain control characters.")

    current = current_name.strip() if isinstance(current_name, str) else None
    if existing_names is not None:
        taken = {
            existing.strip()
            for existing in existing_names
            if isinstance(existing, str) and existing.strip()
        }
        if current:
            taken.discard(current)
        if cleaned.casefold() in {n.casefold() for n in taken}:
            raise ValueError("A profile with that name already exists.")
    return cleaned


def _clean_profile_mapping(raw_profiles: Any) -> dict[str, dict[str, Any]]:
    cleaned: dict[str, dict[str, Any]] = {}
    if not isinstance(raw_profiles, dict):
        return cleaned

    for raw_name, raw_values in raw_profiles.items():
        try:
            name = validate_profile_name(raw_name)
        except ValueError:
            continue
        if name in cleaned:
            continue
        source = copy.deepcopy(raw_values) if isinstance(raw_values, dict) else {}
        apply_key_aliases(source, recurse_profiles=False)
        cleaned[name] = {k: source[k] for k in PROFILE_KEYS if k in source}
    return cleaned


def _choose_active_profile(config: Mapping[str, Any], profiles: Mapping[str, Any]) -> str:
    active = config.get("active_profile")
    if isinstance(active, str):
        try:
            active_name = validate_profile_name(active)
        except ValueError:
            active_name = ""
        if active_name in profiles:
            return active_name
    if DEFAULT_PROFILE_NAME in profiles:
        return DEFAULT_PROFILE_NAME
    return next(iter(profiles))


def apply_active_profile(config: dict[str, Any]) -> None:
    """Copy the active profile onto top-level keys without touching shared settings."""

    profiles = config.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        return
    active = _choose_active_profile(config, profiles)
    config["active_profile"] = active
    values = profile_values(profiles.get(active))
    profiles[active] = values
    for key, value in values.items():
        config[key] = copy.deepcopy(value)


def ensure_profiles(config: dict[str, Any], *, prefer_toplevel: bool = False) -> None:
    """Normalize profiles in place and keep top-level runtime keys in sync."""

    apply_key_aliases(config)
    # Only the shared, top-level settings can supply credentials.
    for key in CREDENTIAL_KEYS:
        if not isinstance(config.get(key), str):
            config[key] = ""

    profiles = _clean_profile_mapping(config.get("profiles"))
    if not profiles:
        name = DEFAULT_PROFILE_NAME
        profiles = {name: profile_values(config)}
        config["active_profile"] = name
    else:
        active = _choose_active_profile(config, profiles)
        config["active_profile"] = active
        if prefer_toplevel:
            profiles[active] = profile_values(config)
        else:
            filled = {
                key: copy.deepcopy(config[key])
                for key in PROFILE_KEYS
                if key in config
            }
            filled.update(profiles[active])
            profiles[active] = profile_values(filled)
        for name, values in list(profiles.items()):
            if name != active:
                profiles[name] = profile_values(values)

    config["profiles"] = profiles
    apply_active_profile(config)


def prepare_config_for_save(config: dict[str, Any]) -> None:
    """Sanitize CONFIG before it is written, snapshotting the active profile."""

    ensure_profiles(config, prefer_toplevel=True)


__all__ = [
    "CONFIG_DEFAULTS",
    "CREDENTIAL_KEYS",
    "DEFAULT_GPT_PROMPT",
    "DEFAULT_PROFILE_NAME",
    "KEY_ALIASES",
    "MAX_PROFILE_NAME_LENGTH",
    "PROFILE_DEFAULTS",
    "PROFILE_KEYS",
    "SHARED_DEFAULTS",
    "SHARED_KEYS",
    "apply_active_profile",
    "apply_key_aliases",
    "ensure_profiles",
    "prepare_config_for_save",
    "profile_values",
    "validate_profile_name",
]
