"""Prompt rendering and extra input-field validation.

This module has no Anki dependency so settings UI and offline tests can import it
without loading aqt.
"""

from __future__ import annotations

import string
from collections.abc import Mapping, Sequence
from typing import Any

RESERVED_PROMPT_ALIASES = frozenset({"word", "sentence", "definition"})
_FORMATTER = string.Formatter()


def validate_extra_fields(rows: Any) -> None:
    """Validate extra prompt inputs. Raises ValueError with a safe message."""

    _normalized_extra_fields(rows)


def render_prompt(config: Mapping[str, Any], note: Any) -> str:
    """Fill gpt_prompt from note fields. Raises ValueError on invalid templates."""

    if not isinstance(config, Mapping):
        raise ValueError("Prompt settings are missing.")

    extras = _normalized_extra_fields(config.get("extra_fields"))
    template = config.get("gpt_prompt", "")
    if template is None:
        template = ""
    if not isinstance(template, str):
        raise ValueError("The prompt template is missing.")

    values = {
        "word": _note_field_value(note, config.get("word_field")),
        "sentence": _note_field_value(note, config.get("sentence_field")),
        "definition": "",
    }
    for alias, field_name in extras:
        values[alias] = _note_field_value(note, field_name)

    for name in _placeholder_names(template):
        if name not in values:
            raise ValueError(
                f"The prompt refers to {{{name}}}, which is not a configured input. "
                "Use {word}, {sentence}, {definition}, or an extra field name."
            )

    try:
        return template.format(**values)
    except (KeyError, ValueError, IndexError):
        raise ValueError(
            "The prompt template could not be filled in. "
            "Check the placeholders and use {{ }} for literal braces."
        ) from None


def _normalized_extra_fields(rows: Any) -> list[tuple[str, str]]:
    if rows is None:
        return []
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise ValueError("Extra input fields must be a list of placeholder names and note fields.")

    normalized: list[tuple[str, str]] = []
    seen: set[str] = set()
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, Mapping):
            raise ValueError(f"Extra input field {index} is invalid.")

        alias = row.get("alias")
        field_name = row.get("field")
        if not isinstance(alias, str) or not alias.strip():
            raise ValueError(f"Extra input field {index} needs a placeholder name.")
        alias = alias.strip()
        if not alias.isidentifier():
            raise ValueError(
                f"Placeholder name {_safe_token(alias)} is not valid. "
                "Use a name that starts with a letter or underscore and contains "
                "only letters, numbers, and underscores."
            )
        if alias in RESERVED_PROMPT_ALIASES:
            raise ValueError(
                f"Placeholder name {_safe_token(alias)} is reserved. "
                "Choose a different name than word, sentence, or definition."
            )
        if alias in seen:
            raise ValueError(
                f"Placeholder name {_safe_token(alias)} is duplicated. "
                "Each extra input needs a unique name."
            )
        if not isinstance(field_name, str) or not field_name.strip():
            raise ValueError(
                f"Placeholder {_safe_token(alias)} needs a note field."
            )

        seen.add(alias)
        normalized.append((alias, field_name.strip()))
    return normalized


def _placeholder_names(template: str) -> list[str]:
    try:
        parsed = list(_FORMATTER.parse(template))
    except ValueError:
        raise ValueError(
            "The prompt template has unmatched braces. Use {{ and }} for literal braces."
        ) from None

    names: list[str] = []
    for _literal, field_name, _format_spec, _conversion in parsed:
        if field_name is None:
            continue
        if _format_spec or _conversion or not field_name.isidentifier():
            raise ValueError(
                "The prompt template contains an invalid placeholder. "
                "Use names like {word} or {sentence}."
            )
        names.append(field_name)
    return names


def _note_field_value(note: Any, field_name: Any) -> str:
    if not isinstance(field_name, str) or not field_name:
        return ""
    if field_name not in note:
        return ""
    value = note[field_name]
    if value is None:
        return ""
    return str(value)


def _safe_token(value: str) -> str:
    text = value if isinstance(value, str) else ""
    if len(text) > 40:
        text = text[:37] + "..."
    return repr(text)


__all__ = [
    "RESERVED_PROMPT_ALIASES",
    "render_prompt",
    "validate_extra_fields",
]
