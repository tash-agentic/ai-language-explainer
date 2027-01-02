"""Offline suggestions. The provider's model list can extend these at runtime."""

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
