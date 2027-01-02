"""Settings profiles: allowlists, defaults, migration, and name checks.

This module has no Anki dependency so tests and the settings UI can import it
without loading aqt.
"""

from __future__ import annotations

import copy
import json
import math
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .prompts import validate_extra_fields


DEFAULT_PROFILE_NAME = "Default"
MAX_PROFILE_NAME_LENGTH = 80

PROFILE_EXPORT_FORMAT = "tash_ai_language_explainer.profile"
PROFILE_EXPORT_SCHEMA_VERSION = 1
PROFILE_FILE_EXTENSION = ".alx-profile.json"
MAX_PROFILE_FILE_BYTES = 1_048_576
VALID_TEXT_PROVIDERS = frozenset({"openai", "gemini", "anthropic"})
VALID_TTS_ENGINES = frozenset({"VoiceVox", "ElevenLabs", "OpenAI TTS", "AivisSpeech"})
VALID_OPENAI_TTS_VOICES = frozenset({
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "fable",
    "nova",
    "onyx",
    "sage",
    "shimmer",
})
MIN_OPENAI_TTS_SPEED = 0.5
MAX_OPENAI_TTS_SPEED = 3.0

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED_STEMS = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
})
_BOOLEAN_PROFILE_KEYS = ("disable_text_generation", "disable_audio", "hide_button")
_STRING_PROFILE_KEYS = (
    "note_type",
    "word_field",
    "sentence_field",
    "explanation_field",
    "explanation_audio_field",
    "openai_model",
    "gemini_model",
    "anthropic_model",
    "gpt_prompt",
    "elevenlabs_voice_id",
)
_STYLE_ID_PROFILE_KEYS = ("aivisspeech_style_id", "voicevox_style_id")
_IMPORTED_PROFILE_FALLBACK_NAME = "Imported Profile"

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
        speed = float(value)
        if not math.isfinite(speed):
            return default
        return speed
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


def unique_profile_name(base_name: str, existing_names: Iterable[str]) -> str:
    """Return a cleaned profile name that does not collide with existing names."""

    cleaned = validate_profile_name(base_name)
    taken = {
        name.strip().casefold()
        for name in existing_names
        if isinstance(name, str) and name.strip()
    }
    if cleaned.casefold() not in taken:
        return cleaned

    suffix_num = 2
    while True:
        suffix = f" ({suffix_num})"
        truncated = cleaned[: MAX_PROFILE_NAME_LENGTH - len(suffix)].rstrip()
        candidate = f"{truncated}{suffix}"
        if candidate.casefold() not in taken:
            return candidate
        suffix_num += 1


def suggested_profile_filename(name: str) -> str:
    """Return a cross-platform filename for a profile export."""

    stem = name if isinstance(name, str) else ""
    stem = _INVALID_FILENAME_CHARS.sub("-", stem)
    stem = re.sub(r"\s+", "-", stem)
    stem = re.sub(r"-{2,}", "-", stem)
    stem = stem.strip(".- ")
    if len(stem) > 64:
        stem = stem[:64].rstrip(".- ")
    if not stem:
        stem = "profile"

    reserved_candidate = stem.split(".", 1)[0].upper()
    if reserved_candidate in _WINDOWS_RESERVED_STEMS:
        stem = f"profile-{stem}"
        if len(stem) > 64:
            stem = stem[:64].rstrip(".- ")
        if not stem:
            stem = "profile"
    return f"{stem}{PROFILE_FILE_EXTENSION}"


def _normalized_export_speed(value: Any) -> float:
    default = float(PROFILE_DEFAULTS["openai_tts_speed"])
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    speed = float(value)
    if not math.isfinite(speed):
        return default
    return min(MAX_OPENAI_TTS_SPEED, max(MIN_OPENAI_TTS_SPEED, speed))


def export_profile_payload(name: str, values: Mapping[str, Any]) -> dict[str, Any]:
    """Return a credential-free export payload for one profile."""

    clean_name = validate_profile_name(name)
    raw = copy.deepcopy(dict(values)) if isinstance(values, Mapping) else {}
    apply_key_aliases(raw, recurse_profiles=False)
    clean_values = profile_values(raw)
    clean_values["openai_tts_speed"] = _normalized_export_speed(
        clean_values.get("openai_tts_speed")
    )
    clean_values = {key: clean_values[key] for key in PROFILE_DEFAULTS}
    return {
        "format": PROFILE_EXPORT_FORMAT,
        "schema_version": PROFILE_EXPORT_SCHEMA_VERSION,
        "name": clean_name,
        "profile": clean_values,
    }


def serialize_profile(name: str, values: Mapping[str, Any]) -> str:
    """Serialize one profile as pretty-printed JSON text."""

    return (
        json.dumps(
            export_profile_payload(name, values),
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    )


def _resolve_imported_profile_name(
    data: Mapping[str, Any],
    fallback_name: str | None,
) -> str:
    if "name" in data and data["name"] is not None and data["name"] != "":
        return validate_profile_name(data["name"])
    if fallback_name:
        try:
            return validate_profile_name(fallback_name)
        except ValueError:
            return _IMPORTED_PROFILE_FALLBACK_NAME
    return _IMPORTED_PROFILE_FALLBACK_NAME


def _strip_extra_field_whitespace(value: Any) -> Any:
    if not isinstance(value, list):
        return value
    stripped: list[Any] = []
    for item in value:
        if isinstance(item, dict):
            alias = item.get("alias")
            field_name = item.get("field")
            stripped.append({
                "alias": alias.strip() if isinstance(alias, str) else alias,
                "field": field_name.strip() if isinstance(field_name, str) else field_name,
            })
        else:
            stripped.append(item)
    return stripped


def _validate_imported_profile_fields(profile: Mapping[str, Any]) -> None:
    if "extra_fields" in profile and profile["extra_fields"] is not None:
        validate_extra_fields(profile["extra_fields"])

    if "text_provider" in profile and profile["text_provider"] is not None:
        provider = profile["text_provider"]
        if provider != "" and not (
            isinstance(provider, str) and provider in VALID_TEXT_PROVIDERS
        ):
            raise ValueError("Profile text provider is invalid.")

    if "tts_engine" in profile and profile["tts_engine"] is not None:
        engine = profile["tts_engine"]
        if engine != "" and not (isinstance(engine, str) and engine in VALID_TTS_ENGINES):
            raise ValueError("Profile speech engine is invalid.")

    if "openai_tts_voice" in profile and profile["openai_tts_voice"] is not None:
        voice = profile["openai_tts_voice"]
        if voice != "" and not (
            isinstance(voice, str) and voice in VALID_OPENAI_TTS_VOICES
        ):
            raise ValueError("Profile OpenAI speech voice is invalid.")

    if "openai_tts_speed" in profile and profile["openai_tts_speed"] is not None:
        speed = profile["openai_tts_speed"]
        if (
            isinstance(speed, bool)
            or not isinstance(speed, (int, float))
            or not math.isfinite(speed)
            or not (MIN_OPENAI_TTS_SPEED <= float(speed) <= MAX_OPENAI_TTS_SPEED)
        ):
            raise ValueError("Profile OpenAI speech speed is invalid.")

    for key in _STYLE_ID_PROFILE_KEYS:
        if key not in profile or profile[key] is None:
            continue
        style_id = profile[key]
        if isinstance(style_id, bool) or not isinstance(style_id, int) or style_id < 0:
            raise ValueError("Profile speech style ID is invalid.")

    for key in _BOOLEAN_PROFILE_KEYS:
        if key not in profile or profile[key] is None:
            continue
        if not isinstance(profile[key], bool):
            raise ValueError("Profile on/off setting is invalid.")

    for key in _STRING_PROFILE_KEYS:
        if key not in profile or profile[key] is None:
            continue
        if not isinstance(profile[key], str):
            raise ValueError("Profile text setting is invalid.")


def parse_profile_text(
    text: str,
    *,
    fallback_name: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Parse exported profile JSON into a name and normalized profile values."""

    if not isinstance(text, str):
        raise ValueError("Profile file must be text.")
    if len(text.encode("utf-8")) > MAX_PROFILE_FILE_BYTES:
        raise ValueError("Profile file is too large.")

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("Profile file is not valid JSON.") from None

    if not isinstance(data, dict):
        raise ValueError("Profile file must contain a JSON object.")
    if data.get("format") != PROFILE_EXPORT_FORMAT:
        raise ValueError("This file is not an AI Language Explainer profile.")

    schema_version = data.get("schema_version")
    if isinstance(schema_version, bool) or not isinstance(schema_version, int):
        raise ValueError("Unsupported profile file version.")
    if schema_version > PROFILE_EXPORT_SCHEMA_VERSION:
        raise ValueError("This profile file requires a newer version of AI Language Explainer.")
    if schema_version != PROFILE_EXPORT_SCHEMA_VERSION:
        raise ValueError("Unsupported profile file version.")

    raw_profile = data.get("profile")
    if not isinstance(raw_profile, dict):
        raise ValueError("Profile file is missing profile settings.")

    name = _resolve_imported_profile_name(data, fallback_name)
    profile_copy = copy.deepcopy(raw_profile)
    apply_key_aliases(profile_copy, recurse_profiles=False)
    profile_copy = {
        key: profile_copy[key] for key in PROFILE_KEYS if key in profile_copy
    }
    _validate_imported_profile_fields(profile_copy)
    if "extra_fields" in profile_copy and profile_copy["extra_fields"] is not None:
        profile_copy["extra_fields"] = _strip_extra_field_whitespace(
            profile_copy["extra_fields"]
        )
    return name, profile_values(profile_copy)


def save_profile_file(path: str | Path, name: str, values: Mapping[str, Any]) -> Path:
    """Write one profile export to disk and return the destination path."""

    target = Path(path)
    target.write_text(serialize_profile(name, values), encoding="utf-8", newline="\n")
    return target


def _fallback_name_from_path(target: Path) -> str:
    filename = target.name
    extension = PROFILE_FILE_EXTENSION
    if filename.casefold().endswith(extension.casefold()):
        return filename[: -len(extension)]
    return target.stem


def load_profile_file(path: str | Path) -> tuple[str, dict[str, Any]]:
    """Read and parse a profile export from disk."""

    target = Path(path)
    if target.stat().st_size > MAX_PROFILE_FILE_BYTES:
        raise ValueError("Profile file is too large.")
    raw = target.read_bytes()
    if len(raw) > MAX_PROFILE_FILE_BYTES:
        raise ValueError("Profile file is too large.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Profile file must be valid UTF-8 text.") from None
    return parse_profile_text(text, fallback_name=_fallback_name_from_path(target))


__all__ = [
    "CONFIG_DEFAULTS",
    "CREDENTIAL_KEYS",
    "DEFAULT_GPT_PROMPT",
    "DEFAULT_PROFILE_NAME",
    "KEY_ALIASES",
    "MAX_OPENAI_TTS_SPEED",
    "MAX_PROFILE_FILE_BYTES",
    "MAX_PROFILE_NAME_LENGTH",
    "MIN_OPENAI_TTS_SPEED",
    "PROFILE_DEFAULTS",
    "PROFILE_EXPORT_FORMAT",
    "PROFILE_EXPORT_SCHEMA_VERSION",
    "PROFILE_FILE_EXTENSION",
    "PROFILE_KEYS",
    "SHARED_DEFAULTS",
    "SHARED_KEYS",
    "VALID_OPENAI_TTS_VOICES",
    "VALID_TEXT_PROVIDERS",
    "VALID_TTS_ENGINES",
    "apply_active_profile",
    "apply_key_aliases",
    "ensure_profiles",
    "export_profile_payload",
    "load_profile_file",
    "parse_profile_text",
    "prepare_config_for_save",
    "profile_values",
    "save_profile_file",
    "serialize_profile",
    "suggested_profile_filename",
    "unique_profile_name",
    "validate_profile_name",
]
