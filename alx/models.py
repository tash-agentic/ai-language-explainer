"""Offline suggestions and per-model reasoning capabilities.

The provider's model list can extend suggestions at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from types import MappingProxyType
from typing import Mapping

PROVIDERS = {"openai": "OpenAI", "gemini": "Google Gemini", "anthropic": "Anthropic Claude"}
MODELS = {
    "openai": (
        "gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra",
        "gpt-5.4-mini", "gpt-5.4-nano", "gpt-5.4", "gpt-5.4-pro",
        "gpt-5-mini", "gpt-5-nano", "gpt-5", "gpt-4.1", "gpt-4.1-mini",
        "gpt-4.1-nano", "gpt-4o", "gpt-4o-mini", "gpt-3.5-turbo",
    ),
    "gemini": (
        "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
        "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro",
    ),
    "anthropic": (
        "claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6",
        "claude-fable-5-2", "claude-sonnet-4-6", "claude-haiku-4-5",
    ),
}


# Review criteria and examples: .agents/references/model-recommendations.md
# Only canonical IDs. Never infer suitability from a family prefix or price.
RECOMMENDED = {
    "openai": {
        "gpt-6-luna": "Quick explanations for everyday review and batches.",
        "gpt-6.1-terra": "Natural wording for simpler, read-aloud explanations.",
        "gpt-6.2-sol": "Nuance, idioms and prompts with several context fields.",
        "gpt-5.4-mini": "A compact alternative for tightly structured prompts.",
    },
    "gemini": {
        "gemini-3.8-flash": "Contextual explanations and ambiguous word senses.",
        "gemini-3.5-flash-lite": "Short definitions and high-volume review.",
    },
    "anthropic": {
        "claude-haiku-5-5": "Brief explanations for quick review.",
        "claude-sonnet-5-6": "Natural rewrites with language and level constraints.",
        "claude-opus-5-6": "Subtle register, idioms and complex context.",
    },
}

DEFAULT_REASONING_LEVEL = "default"
REASONING_LEVEL_LABELS: Mapping[str, str] = MappingProxyType({
    "default": "Model default",
    "none": "None",
    "off": "Off",
    "between_tools": "Between tools",
    "minimal": "Minimal",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra high",
    "max": "Max",
    "dynamic": "Dynamic",
})
VALID_REASONING_LEVELS = frozenset(REASONING_LEVEL_LABELS)

_EMPTY_BUDGETS: Mapping[str, int] = MappingProxyType({})
_GEMINI_25_FLASH_BUDGETS: Mapping[str, int] = MappingProxyType({
    "off": 0,
    "low": 1024,
    "medium": 8192,
    "high": 24576,
    "dynamic": -1,
})
_GEMINI_25_PRO_BUDGETS: Mapping[str, int] = MappingProxyType({
    "low": 1024,
    "medium": 8192,
    "high": 32768,
    "dynamic": -1,
})
_ANTHROPIC_MANUAL_BUDGETS: Mapping[str, int] = MappingProxyType({
    "low": 1024,
    "medium": 4096,
    "high": 12288,
})

_SNAPSHOT_SUFFIX = re.compile(
    r"(?:-\d{4}-\d{2}-\d{2}|-\d{8}|-(?:preview|exp)(?:-\d{2,4}(?:-\d{2,4})?)?|-\d{3}|-latest)$"
)


@dataclass(frozen=True)
class ReasoningSpec:
    """Reasoning control options supported by one provider + model pair."""

    provider: str
    mode: str
    levels: tuple[str, ...] = ()
    default_level: str | None = None
    known: bool = True
    budgets: Mapping[str, int] = field(default_factory=lambda: _EMPTY_BUDGETS)

    @property
    def supported(self) -> bool:
        return bool(self.levels) and self.mode != "none"

    def accepts(self, level: str) -> bool:
        normalized = normalize_reasoning_level(level)
        if normalized == DEFAULT_REASONING_LEVEL:
            return True
        return self.supported and normalized in self.levels


def normalize_reasoning_level(level: object) -> str:
    """Return a canonical reasoning level string, defaulting empty/None to 'default'."""

    if level is None:
        return DEFAULT_REASONING_LEVEL
    if not isinstance(level, str):
        return DEFAULT_REASONING_LEVEL
    cleaned = level.strip().lower()
    if not cleaned:
        return DEFAULT_REASONING_LEVEL
    return cleaned


def reasoning_level_label(level: str, *, default_level: str | None = None) -> str:
    """Human-readable label for a reasoning level option."""

    normalized = normalize_reasoning_level(level)
    if normalized == DEFAULT_REASONING_LEVEL:
        if default_level and default_level in REASONING_LEVEL_LABELS:
            return f"Model default ({REASONING_LEVEL_LABELS[default_level].lower()})"
        return REASONING_LEVEL_LABELS[DEFAULT_REASONING_LEVEL]
    return REASONING_LEVEL_LABELS.get(normalized, normalized)


def _strip_snapshots(name: str) -> str:
    cleaned = name
    while True:
        updated = _SNAPSHOT_SUFFIX.sub("", cleaned)
        if updated == cleaned:
            return cleaned
        cleaned = updated


def _openai_reasoning_spec(model: str) -> ReasoningSpec:
    base = model[3:].split(":", 1)[0] if model.startswith("ft:") else model
    # Chat-only and non-reasoning preview aliases must be detected before stripping suffixes.
    if (
        base == "chatgpt-4o-latest"
        or base.endswith("-chat-latest")
        or "-chat-" in base
        or base == "o1-preview"
        or base.startswith(("o1-preview-", "o1-mini"))
    ):
        return ReasoningSpec("openai", "none")

    canonical = _strip_snapshots(base)

    # Known non-reasoning families.
    if (
        canonical in {"gpt-4", "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano", "o1-mini", "o1-preview"}
        or canonical.startswith(("gpt-3.5", "gpt-4-", "gpt-4o-", "gpt-4.1-"))
    ):
        return ReasoningSpec("openai", "none")

    # GPT-6 family.
    if canonical in {"gpt-6-luna", "gpt-6.1-luna", "gpt-6.1-terra", "gpt-6-terra", "gpt-6-sol"}:
        return ReasoningSpec("openai", "openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium")
    if canonical in {
        "gpt-6.1-sol",
        "gpt-6.2-sol",
        "gpt-6.3-astra",
        "gpt-6.2-astra",
        "gpt-6.1-astra",
        "gpt-6-astra",
    }:
        return ReasoningSpec("openai", "openai_effort", ("low", "medium", "high", "xhigh", "max"), "medium")

    # GPT-5.6 / GPT-5.5 / GPT-5.4 families.
    if canonical in {
        "gpt-5.6",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "gpt-5.6-luna",
        "gpt-5.6-mini",
        "gpt-5.6-nano",
    }:
        return ReasoningSpec("openai", "openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium")
    if canonical == "gpt-5.5-pro":
        return ReasoningSpec("openai", "openai_effort", ("medium", "high", "xhigh"), "high")
    if canonical == "gpt-5.4-pro":
        return ReasoningSpec("openai", "openai_effort", ("medium", "high", "xhigh"), "medium")
    if canonical in {"gpt-5.5", "gpt-5.5-mini", "gpt-5.5-nano"}:
        return ReasoningSpec("openai", "openai_effort", ("none", "low", "medium", "high", "xhigh"), "medium")
    if canonical in {"gpt-5.4", "gpt-5.4-mini", "gpt-5.4-nano"}:
        return ReasoningSpec("openai", "openai_effort", ("none", "low", "medium", "high", "xhigh"), "none")

    # GPT-5.3 / GPT-5.2 / GPT-5.1 / GPT-5 families.
    if canonical == "gpt-5.2-pro":
        return ReasoningSpec("openai", "openai_effort", ("medium", "high", "xhigh"), "medium")
    if canonical in {"gpt-5.2-codex", "gpt-5.3-codex"}:
        return ReasoningSpec("openai", "openai_effort", ("low", "medium", "high", "xhigh"), "medium")
    if canonical in {"gpt-5.2", "gpt-5.3"}:
        return ReasoningSpec("openai", "openai_effort", ("none", "low", "medium", "high", "xhigh"), "none")
    if canonical in {"gpt-5.1-codex", "gpt-5.1-codex-mini", "gpt-5.1-codex-max"}:
        levels = ("low", "medium", "high", "xhigh") if canonical.endswith("-max") else ("low", "medium", "high")
        return ReasoningSpec("openai", "openai_effort", levels, "medium")
    if canonical == "gpt-5.1":
        return ReasoningSpec("openai", "openai_effort", ("none", "low", "medium", "high"), "none")
    if canonical == "gpt-5-pro":
        return ReasoningSpec("openai", "openai_effort", ("high",), "high")
    if canonical in {"gpt-5", "gpt-5-mini", "gpt-5-nano"}:
        return ReasoningSpec("openai", "openai_effort", ("minimal", "low", "medium", "high"), "medium")

    # o-series reasoning models.
    if canonical in {"o3-deep-research", "o4-mini-deep-research"}:
        return ReasoningSpec("openai", "openai_effort", ("medium",), "medium")
    if canonical in {"o1", "o1-pro", "o3", "o3-mini", "o3-pro", "o4-mini"}:
        return ReasoningSpec("openai", "openai_effort", ("low", "medium", "high"), "medium")

    # Unknown / future OpenAI model: expose all OpenAI levels with unknown flag.
    return ReasoningSpec(
        "openai",
        "openai_effort",
        ("none", "minimal", "low", "medium", "high", "xhigh", "max"),
        None,
        known=False,
    )


def _gemini_reasoning_spec(model: str) -> ReasoningSpec:
    base = model[len("models/"):] if model.startswith("models/") else model
    canonical = _strip_snapshots(base)

    # Known non-configurable legacy Gemini models.
    if (
        canonical == "gemini-pro"
        or canonical.startswith(("gemini-1.", "gemini-2.0"))
    ):
        return ReasoningSpec("gemini", "none")

    # Gemini 2.5 series uses thinkingBudget token ceilings.
    if canonical == "gemini-2.5-flash-lite":
        return ReasoningSpec(
            "gemini",
            "gemini_budget",
            ("off", "low", "medium", "high", "dynamic"),
            "off",
            budgets=_GEMINI_25_FLASH_BUDGETS,
        )
    if canonical == "gemini-2.5-flash":
        return ReasoningSpec(
            "gemini",
            "gemini_budget",
            ("off", "low", "medium", "high", "dynamic"),
            "dynamic",
            budgets=_GEMINI_25_FLASH_BUDGETS,
        )
    if canonical == "gemini-2.5-pro":
        return ReasoningSpec(
            "gemini",
            "gemini_budget",
            ("low", "medium", "high", "dynamic"),
            "dynamic",
            budgets=_GEMINI_25_PRO_BUDGETS,
        )

    # Gemini 3.x series uses thinkingLevel enums.
    if canonical == "gemini-3.8-flash":
        return ReasoningSpec("gemini", "gemini_level", ("low", "medium", "high"), "medium")
    if canonical in {"gemini-3-flash", "gemini-3.0-flash"}:
        return ReasoningSpec("gemini", "gemini_level", ("minimal", "low", "medium", "high"), "high")
    if canonical in {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite"} or (
        canonical.startswith("gemini-3") and "flash-lite" in canonical
    ):
        return ReasoningSpec("gemini", "gemini_level", ("minimal", "low", "medium", "high"), "minimal")
    if canonical in {"gemini-3-pro", "gemini-3.0-pro"}:
        return ReasoningSpec("gemini", "gemini_level", ("low", "high"), "high")
    if (
        canonical == "gemini-3.1-pro-preview-customtools"
        or (canonical.startswith("gemini-3.") and canonical.endswith("-pro"))
        or canonical.startswith("gemini-3.1-pro-")
    ):
        return ReasoningSpec("gemini", "gemini_level", ("low", "medium", "high"), "high")
    if canonical == "gemini-robotics-er-2":
        return ReasoningSpec("gemini", "gemini_level", ("minimal", "low", "medium", "high"), "high")
    if canonical.startswith("gemini-3") and "flash" in canonical:
        return ReasoningSpec("gemini", "gemini_level", ("minimal", "low", "medium", "high"), "medium")

    # Gemini 4 / Helium series uses thinkingLevel enums.
    if canonical in {"gemini-4-neon", "gemini-4-hydrogen"}:
        return ReasoningSpec("gemini", "gemini_level", ("low", "medium", "high", "xhigh"), "high")
    if canonical in {"gemini-4-carbon", "gemini-4-argon"}:
        return ReasoningSpec("gemini", "gemini_level", ("low", "medium", "high"), "medium")
    if canonical == "gemini-helium":
        return ReasoningSpec("gemini", "gemini_level", ("minimal", "low", "medium", "high", "xhigh"), "high")

    # Unknown / future Gemini model: expose thinkingLevel tiers with unknown flag.
    return ReasoningSpec(
        "gemini",
        "gemini_level",
        ("minimal", "low", "medium", "high", "xhigh"),
        None,
        known=False,
    )


def _anthropic_reasoning_spec(model: str) -> ReasoningSpec:
    # Preview aliases whose capabilities differ from stripped names must match first.
    if model == "claude-mythos-preview" or model.startswith("claude-mythos-preview-"):
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("low", "medium", "high", "max"),
            "high",
        )

    canonical = _strip_snapshots(model)

    # Known non-reasoning Claude models.
    if canonical.startswith(("claude-2", "claude-instant", "claude-3-5-", "claude-3-opus", "claude-3-sonnet", "claude-3-haiku")):
        return ReasoningSpec("anthropic", "none")

    # Claude 5.x series: adaptive thinking + effort.
    if canonical == "claude-haiku-5-5":
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("off", "low", "medium", "high", "xhigh", "max"),
            "medium",
        )
    if canonical in {"claude-opus-5", "claude-opus-5-0", "claude-sonnet-5", "claude-sonnet-5-0"}:
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("off", "low", "medium", "high", "xhigh", "max"),
            "high",
        )
    if canonical == "claude-sonnet-5-5":
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("between_tools", "low", "medium", "high", "xhigh", "max"),
            "high",
        )
    if canonical in {"claude-sonnet-5-6", "claude-opus-5-6", "claude-opus-5-5"}:
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("low", "medium", "high", "xhigh", "max"),
            "medium",
        )
    if canonical in {
        "claude-fable-5",
        "claude-fable-5-0",
        "claude-fable-5-1",
        "claude-fable-5-2",
        "claude-mythos-5",
        "claude-mythos-5-0",
        "claude-mythos-5-1",
        "claude-mythos-5-2",
    }:
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("low", "medium", "high", "xhigh", "max"),
            "high",
        )

    # Claude 4.8 / 4.7 / 4.6 series: thinking is off when omitted; adaptive + effort when enabled.
    if canonical in {"claude-opus-4-8", "claude-opus-4-7"}:
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("off", "low", "medium", "high", "xhigh", "max"),
            "off",
        )
    if canonical in {"claude-sonnet-4-6", "claude-opus-4-6"}:
        return ReasoningSpec(
            "anthropic",
            "anthropic_adaptive",
            ("off", "low", "medium", "high", "max"),
            "off",
        )

    # Claude Opus 4.5 supports manual thinking budgets alongside native effort.
    if canonical == "claude-opus-4-5":
        return ReasoningSpec(
            "anthropic",
            "anthropic_budget_effort",
            ("off", "low", "medium", "high"),
            "off",
            budgets=_ANTHROPIC_MANUAL_BUDGETS,
        )

    # Claude 4.5 / 4.1 / 4.0 / 3.7 series: manual extended thinking with budget_tokens.
    if canonical in {
        "claude-haiku-4-5",
        "claude-sonnet-4-5",
        "claude-sonnet-4-0",
        "claude-opus-4-0",
        "claude-sonnet-4",
        "claude-opus-4",
        "claude-opus-4-1",
        "claude-3-7-sonnet",
    }:
        return ReasoningSpec(
            "anthropic",
            "anthropic_budget",
            ("off", "low", "medium", "high"),
            "off",
            budgets=_ANTHROPIC_MANUAL_BUDGETS,
        )

    # Unknown / future Claude model: expose adaptive effort tiers with unknown flag.
    return ReasoningSpec(
        "anthropic",
        "anthropic_adaptive",
        ("off", "low", "medium", "high", "xhigh", "max"),
        None,
        known=False,
    )


def reasoning_spec(provider: str, model: str) -> ReasoningSpec:
    """Return the reasoning capabilities for a provider and model ID."""

    provider_id = provider.strip().lower() if isinstance(provider, str) else ""
    if provider_id not in PROVIDERS:
        return ReasoningSpec(provider_id, "none", known=False)
    model_id = model.strip().lower() if isinstance(model, str) else ""
    if not model_id:
        return ReasoningSpec(provider_id, "none", known=False)
    if provider_id == "openai":
        return _openai_reasoning_spec(model_id)
    if provider_id == "gemini":
        return _gemini_reasoning_spec(model_id)
    return _anthropic_reasoning_spec(model_id)


def reasoning_hint(spec: ReasoningSpec, level: str) -> str:
    """Short user-facing note explaining what the chosen reasoning level sends."""

    normalized = normalize_reasoning_level(level)
    if not spec.supported:
        if spec.known:
            return "This model does not support configurable reasoning levels."
        return "Choose a model to configure reasoning."

    provider_name = PROVIDERS.get(spec.provider, spec.provider)
    unknown_note = (
        f" Unrecognized model ID — showing all {provider_name} levels; use Model default if rejected."
        if not spec.known
        else ""
    )

    if normalized == DEFAULT_REASONING_LEVEL:
        if spec.default_level:
            default_label = REASONING_LEVEL_LABELS.get(spec.default_level, spec.default_level).lower()
            return f"Uses the model's default reasoning level ({default_label}).{unknown_note}"
        return f"Uses the provider's default reasoning setting.{unknown_note}"

    if spec.mode == "openai_effort":
        if normalized == "none":
            return f"Disables OpenAI reasoning (effort: none).{unknown_note}"
        return f"Sends OpenAI reasoning effort: {normalized}.{unknown_note}"

    if spec.mode == "gemini_level":
        return f"Sends Gemini thinkingLevel: {normalized.upper()}.{unknown_note}"

    if spec.mode == "gemini_budget":
        budget = spec.budgets.get(normalized)
        if budget == 0:
            return "Disables Gemini thinking (thinkingBudget: 0)."
        if budget == -1:
            return "Lets Gemini choose the thinking budget dynamically (thinkingBudget: -1)."
        if isinstance(budget, int):
            return f"Sets Gemini thinkingBudget to {budget:,} tokens."
        return f"Configures Gemini thinking budget ({normalized})."

    if spec.mode == "anthropic_adaptive":
        if normalized == "off":
            return f"Disables Claude thinking for this request.{unknown_note}"
        if normalized == "between_tools":
            return f"Suppresses upfront Claude thinking for this request (thinking: between_tools).{unknown_note}"
        return f"Uses Claude adaptive thinking with {normalized} effort.{unknown_note}"

    if spec.mode in {"anthropic_budget", "anthropic_budget_effort"}:
        if normalized == "off":
            return "Disables Claude extended thinking."
        budget = spec.budgets.get(normalized)
        effort_suffix = f" with {normalized} effort" if spec.mode == "anthropic_budget_effort" else ""
        if isinstance(budget, int):
            return f"Enables Claude extended thinking ({budget:,}-token budget){effort_suffix}."
        return f"Enables Claude extended thinking ({normalized}){effort_suffix}."

    return unknown_note.strip()


def higher_cost(model: str) -> bool:
    """Conservative family hints, not a live price guarantee."""
    name = model.lower()
    if name.startswith("ft:"):
        return True
    if any(token in name for token in ("-pro", "opus", "fable", "astra", "carbon")):
        return True
    if any(token in name for token in ("mini", "nano", "luna", "flash", "haiku")):
        return False
    return name.startswith(("gpt-5", "gpt-6", "o1", "o3", "claude-sonnet", "gemini-4"))


def suggestions(provider, fetched, hide_expensive, recommended_only=False):
    choices = dict.fromkeys((*MODELS[provider], *fetched))
    return [
        name for name in choices
        if (not recommended_only or name in RECOMMENDED[provider])
        and (not hide_expensive or not higher_cost(name))
    ]
