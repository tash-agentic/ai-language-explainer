"""Offline coverage of cost hints, editable suggestions, and reasoning specs."""

import unittest

from alx.models import (
    DEFAULT_REASONING_LEVEL,
    MODELS,
    RECOMMENDED,
    higher_cost,
    normalize_reasoning_level,
    reasoning_hint,
    reasoning_level_label,
    reasoning_spec,
    suggestions,
)
from alx.profiles import PROFILE_DEFAULTS


class ModelTests(unittest.TestCase):
    def test_recommendations_offer_distinct_choices_and_keep_profile_defaults(self):
        self.assertEqual(set(RECOMMENDED), set(MODELS))
        for provider, curated in RECOMMENDED.items():
            with self.subTest(provider=provider):
                choices = suggestions(provider, [], False, True)
                self.assertGreaterEqual(len(choices), 2)
                self.assertLess(len(choices), len(MODELS[provider]))
                self.assertEqual(set(choices), set(curated))
                self.assertIn(PROFILE_DEFAULTS[provider + "_model"], suggestions(provider, [], True, True))

    def test_recommended_only_excludes_duplicates_legacy_and_specialists(self):
        fetched = ["gpt-6-luna", "gpt-6-luna-2026-11-01", "gpt-test-codex", "ft:gpt-6-luna:foo"]
        choices = suggestions("openai", fetched, False, True)
        self.assertEqual(choices.count("gpt-6-luna"), 1)
        for other in [*fetched[1:], "gpt-3.5-turbo", "gpt-4.1-nano"]:
            self.assertNotIn(other, choices)
            self.assertIn(other, suggestions("openai", fetched, False, False))
        self.assertNotIn("gemini-2.5-pro", suggestions("gemini", [], False, True))
        self.assertNotIn("claude-sonnet-4-6", suggestions("anthropic", [], False, True))

    def test_cost_and_recommendation_filters_are_independent(self):
        for cost in (True, False):
            for recommended in (True, False):
                with self.subTest(cost=cost, recommended=recommended):
                    result = suggestions("openai", ["gpt-new-mini"], cost, recommended)
                    self.assertIn("gpt-6-luna", result)
                    self.assertEqual("gpt-6.2-sol" in result, not cost)
                    self.assertEqual("gpt-new-mini" in result, not recommended)
                    self.assertEqual("gpt-5.4-pro" in result, not recommended and not cost)

    def test_provider_defaults_remain_visible_under_the_default_filter(self):
        for provider in MODELS:
            self.assertIn(PROFILE_DEFAULTS[provider + "_model"], suggestions(provider, [], True))

    def test_filter_includes_fetched_and_offline_models(self):
        fetched = ["gpt-6.3-astra", "gpt-4.1", "gpt-new-pro", "gpt-new-mini"]
        shown = suggestions("openai", fetched, False)
        self.assertEqual(shown.count("gpt-4.1"), 1)
        self.assertIn("gpt-6.3-astra", shown)
        self.assertIn("gpt-new-pro", shown)
        hidden = suggestions("openai", fetched, True)
        self.assertNotIn("gpt-6.3-astra", hidden)
        self.assertNotIn("gpt-new-pro", hidden)
        self.assertIn("gpt-new-mini", hidden)

    def test_cost_hints_also_cover_typed_and_versioned_ids(self):
        for model in ("claude-opus-5-6", "Claude-Sonnet-5-6", "gemini-2.5-pro", "o3", "ft:gpt-5:custom"):
            self.assertTrue(higher_cost(model))
        for model in ("gpt-5.4-nano", "gpt-6-luna", "gemini-3.8-flash", "claude-haiku-5-5"):
            self.assertFalse(higher_cost(model))

    def test_all_curated_models_have_known_reasoning_specs(self):
        for provider, model_ids in MODELS.items():
            for model in model_ids:
                with self.subTest(provider=provider, model=model):
                    spec = reasoning_spec(provider, model)
                    self.assertTrue(spec.known)
                    self.assertTrue(spec.accepts(DEFAULT_REASONING_LEVEL))

    def test_openai_reasoning_levels_match_model_capabilities(self):
        cases = {
            "gpt-6-luna": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-6-sol": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-6.1-terra": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-6.1-sol": ("openai_effort", ("low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-6.2-sol": ("openai_effort", ("low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-6.3-astra": ("openai_effort", ("low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-6.2-astra": ("openai_effort", ("low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-5.6": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-5.6-sol": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-5.6-terra": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-5.6-luna": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-5.6-mini": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-5.6-nano": ("openai_effort", ("none", "low", "medium", "high", "xhigh", "max"), "medium"),
            "gpt-5.5": ("openai_effort", ("none", "low", "medium", "high", "xhigh"), "medium"),
            "gpt-5.5-pro": ("openai_effort", ("medium", "high", "xhigh"), "high"),
            "gpt-5.4": ("openai_effort", ("none", "low", "medium", "high", "xhigh"), "none"),
            "gpt-5.4-mini": ("openai_effort", ("none", "low", "medium", "high", "xhigh"), "none"),
            "gpt-5.4-nano": ("openai_effort", ("none", "low", "medium", "high", "xhigh"), "none"),
            "gpt-5.4-pro": ("openai_effort", ("medium", "high", "xhigh"), "medium"),
            "gpt-5.2-pro": ("openai_effort", ("medium", "high", "xhigh"), "medium"),
            "gpt-5.2": ("openai_effort", ("none", "low", "medium", "high", "xhigh"), "none"),
            "gpt-5.1": ("openai_effort", ("none", "low", "medium", "high"), "none"),
            "gpt-5-pro": ("openai_effort", ("high",), "high"),
            "gpt-5": ("openai_effort", ("minimal", "low", "medium", "high"), "medium"),
            "gpt-5-mini": ("openai_effort", ("minimal", "low", "medium", "high"), "medium"),
            "gpt-5-nano": ("openai_effort", ("minimal", "low", "medium", "high"), "medium"),
            "o3": ("openai_effort", ("low", "medium", "high"), "medium"),
            "o4-mini": ("openai_effort", ("low", "medium", "high"), "medium"),
        }
        for model, (mode, levels, default_level) in cases.items():
            with self.subTest(model=model):
                spec = reasoning_spec("openai", model)
                self.assertTrue(spec.known)
                self.assertTrue(spec.supported)
                self.assertEqual(spec.mode, mode)
                self.assertEqual(spec.levels, levels)
                self.assertEqual(spec.default_level, default_level)

        for unsupported in (
            "gpt-4.1",
            "gpt-4.1-mini",
            "gpt-4.1-nano",
            "gpt-4o",
            "gpt-4o-mini",
            "gpt-3.5-turbo",
            "chatgpt-4o-latest",
            "gpt-5-chat-latest",
            "o1-mini",
            "o1-preview",
            "ft:gpt-4.1-mini:org:custom:1",
        ):
            with self.subTest(unsupported=unsupported):
                spec = reasoning_spec("openai", unsupported)
                self.assertTrue(spec.known)
                self.assertFalse(spec.supported)
                self.assertEqual(spec.levels, ())
                self.assertFalse(spec.accepts("low"))

    def test_gemini_reasoning_levels_match_model_capabilities(self):
        cases = {
            "gemini-3.8-flash": ("gemini_level", ("low", "medium", "high"), "medium"),
            "gemini-3-flash-preview": ("gemini_level", ("minimal", "low", "medium", "high"), "high"),
            "gemini-3.6-flash": ("gemini_level", ("minimal", "low", "medium", "high"), "medium"),
            "gemini-3.5-flash-lite": ("gemini_level", ("minimal", "low", "medium", "high"), "minimal"),
            "gemini-3.1-flash-lite": ("gemini_level", ("minimal", "low", "medium", "high"), "minimal"),
            "gemini-3-pro": ("gemini_level", ("low", "high"), "high"),
            "gemini-3.1-pro": ("gemini_level", ("low", "medium", "high"), "high"),
            "gemini-3.1-pro-preview-customtools": ("gemini_level", ("low", "medium", "high"), "high"),
            "gemini-robotics-er-2-preview": ("gemini_level", ("minimal", "low", "medium", "high"), "high"),
            "gemini-4-neon": ("gemini_level", ("low", "medium", "high", "xhigh"), "high"),
            "gemini-4-carbon": ("gemini_level", ("low", "medium", "high"), "medium"),
            "gemini-helium": ("gemini_level", ("minimal", "low", "medium", "high", "xhigh"), "high"),
            "gemini-2.5-flash": ("gemini_budget", ("off", "low", "medium", "high", "dynamic"), "dynamic"),
            "gemini-2.5-flash-lite": ("gemini_budget", ("off", "low", "medium", "high", "dynamic"), "off"),
            "gemini-2.5-pro": ("gemini_budget", ("low", "medium", "high", "dynamic"), "dynamic"),
        }
        for model, (mode, levels, default_level) in cases.items():
            with self.subTest(model=model):
                spec = reasoning_spec("gemini", model)
                self.assertTrue(spec.known)
                self.assertTrue(spec.supported)
                self.assertEqual(spec.mode, mode)
                self.assertEqual(spec.levels, levels)
                self.assertEqual(spec.default_level, default_level)

        self.assertFalse(reasoning_spec("gemini", "gemini-3.8-flash").accepts("minimal"))
        self.assertFalse(reasoning_spec("gemini", "gemini-3.1-pro-preview-customtools").accepts("xhigh"))
        self.assertFalse(reasoning_spec("gemini", "gemini-robotics-er-2-preview").accepts("xhigh"))
        self.assertFalse(reasoning_spec("gemini", "gemini-2.5-pro").accepts("off"))
        self.assertEqual(reasoning_spec("gemini", "gemini-2.5-flash").budgets["off"], 0)
        self.assertEqual(reasoning_spec("gemini", "gemini-2.5-flash").budgets["dynamic"], -1)
        self.assertEqual(reasoning_spec("gemini", "gemini-2.5-pro").budgets["high"], 32768)

        for unsupported in ("gemini-2.0-flash", "gemini-2.0-flash-exp", "gemini-1.5-pro", "gemini-pro"):
            with self.subTest(unsupported=unsupported):
                spec = reasoning_spec("gemini", unsupported)
                self.assertTrue(spec.known)
                self.assertFalse(spec.supported)

    def test_anthropic_reasoning_levels_match_model_capabilities(self):
        cases = {
            "claude-haiku-5-5": ("anthropic_adaptive", ("off", "low", "medium", "high", "xhigh", "max"), "medium"),
            "claude-sonnet-5-6": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "medium"),
            "claude-opus-5-6": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "medium"),
            "claude-opus-5": ("anthropic_adaptive", ("off", "low", "medium", "high", "xhigh", "max"), "high"),
            "claude-opus-5-0": ("anthropic_adaptive", ("off", "low", "medium", "high", "xhigh", "max"), "high"),
            "claude-sonnet-5": ("anthropic_adaptive", ("off", "low", "medium", "high", "xhigh", "max"), "high"),
            "claude-sonnet-5-0": ("anthropic_adaptive", ("off", "low", "medium", "high", "xhigh", "max"), "high"),
            "claude-sonnet-5-5": ("anthropic_adaptive", ("between_tools", "low", "medium", "high", "xhigh", "max"), "high"),
            "claude-fable-5": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "high"),
            "claude-fable-5-2": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "high"),
            "claude-fable-5-1": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "high"),
            "claude-mythos-5": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "high"),
            "claude-mythos-5-1": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "high"),
            "claude-mythos-5-2": ("anthropic_adaptive", ("low", "medium", "high", "xhigh", "max"), "high"),
            "claude-mythos-preview": ("anthropic_adaptive", ("low", "medium", "high", "max"), "high"),
            "claude-opus-4-8": ("anthropic_adaptive", ("off", "low", "medium", "high", "xhigh", "max"), "off"),
            "claude-opus-4-7": ("anthropic_adaptive", ("off", "low", "medium", "high", "xhigh", "max"), "off"),
            "claude-sonnet-4-6": ("anthropic_adaptive", ("off", "low", "medium", "high", "max"), "off"),
            "claude-opus-4-6": ("anthropic_adaptive", ("off", "low", "medium", "high", "max"), "off"),
            "claude-opus-4-5": ("anthropic_budget_effort", ("off", "low", "medium", "high"), "off"),
            "claude-haiku-4-5": ("anthropic_budget", ("off", "low", "medium", "high"), "off"),
            "claude-sonnet-4-5": ("anthropic_budget", ("off", "low", "medium", "high"), "off"),
            "claude-3-7-sonnet": ("anthropic_budget", ("off", "low", "medium", "high"), "off"),
        }
        for model, (mode, levels, default_level) in cases.items():
            with self.subTest(model=model):
                spec = reasoning_spec("anthropic", model)
                self.assertTrue(spec.known)
                self.assertTrue(spec.supported)
                self.assertEqual(spec.mode, mode)
                self.assertEqual(spec.levels, levels)
                self.assertEqual(spec.default_level, default_level)

        self.assertFalse(reasoning_spec("anthropic", "claude-sonnet-5-6").accepts("off"))
        self.assertFalse(reasoning_spec("anthropic", "claude-sonnet-5-6").accepts("between_tools"))
        self.assertFalse(reasoning_spec("anthropic", "claude-sonnet-5-5").accepts("off"))
        self.assertTrue(reasoning_spec("anthropic", "claude-sonnet-5-5").accepts("between_tools"))
        self.assertFalse(reasoning_spec("anthropic", "claude-fable-5").accepts("off"))
        self.assertFalse(reasoning_spec("anthropic", "claude-fable-5-1").accepts("off"))
        self.assertFalse(reasoning_spec("anthropic", "claude-mythos-5").accepts("off"))
        self.assertFalse(reasoning_spec("anthropic", "claude-mythos-5-1").accepts("off"))
        self.assertFalse(reasoning_spec("anthropic", "claude-mythos-preview").accepts("off"))
        self.assertFalse(reasoning_spec("anthropic", "claude-mythos-preview").accepts("xhigh"))
        self.assertTrue(reasoning_spec("anthropic", "claude-opus-5").accepts("off"))
        self.assertTrue(reasoning_spec("anthropic", "claude-sonnet-5").accepts("off"))
        self.assertTrue(reasoning_spec("anthropic", "claude-opus-4-7").accepts("off"))
        self.assertFalse(reasoning_spec("anthropic", "claude-sonnet-4-6").accepts("xhigh"))
        self.assertFalse(reasoning_spec("anthropic", "claude-haiku-4-5").accepts("max"))
        for unsupported in ("claude-3-5-sonnet-20241022", "claude-3-haiku-20240307", "claude-2.1"):
            with self.subTest(unsupported=unsupported):
                spec = reasoning_spec("anthropic", unsupported)
                self.assertTrue(spec.known)
                self.assertFalse(spec.supported)

    def test_snapshot_suffixes_prefixes_and_unknown_models(self):
        self.assertEqual(
            reasoning_spec("openai", "gpt-6-luna-2026-11-01").levels,
            reasoning_spec("openai", "gpt-6-luna").levels,
        )
        self.assertEqual(
            reasoning_spec("openai", "ft:gpt-5-mini:org:custom:abc").levels,
            reasoning_spec("openai", "gpt-5-mini").levels,
        )
        self.assertEqual(
            reasoning_spec("gemini", "models/gemini-2.5-flash-preview-05-20").mode,
            "gemini_budget",
        )
        self.assertEqual(
            reasoning_spec("anthropic", "claude-sonnet-4-20250514").mode,
            "anthropic_budget",
        )
        self.assertEqual(
            reasoning_spec("anthropic", "claude-sonnet-4-6-20260217").levels,
            reasoning_spec("anthropic", "claude-sonnet-4-6").levels,
        )

        unknown_openai = reasoning_spec("openai", "gpt-9-experimental")
        self.assertFalse(unknown_openai.known)
        self.assertTrue(unknown_openai.supported)
        self.assertIn("xhigh", unknown_openai.levels)
        self.assertIn("Unrecognized model ID", reasoning_hint(unknown_openai, "high"))

        self.assertEqual(normalize_reasoning_level("  HIGH "), "high")
        self.assertEqual(normalize_reasoning_level(""), DEFAULT_REASONING_LEVEL)
        self.assertEqual(normalize_reasoning_level(None), DEFAULT_REASONING_LEVEL)
        self.assertEqual(
            reasoning_level_label("default", default_level="medium"),
            "Model default (medium)",
        )
        self.assertEqual(reasoning_level_label("xhigh"), "Extra high")
