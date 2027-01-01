"""Offline coverage of cost hints and editable suggestions."""

import unittest

from alx.models import MODELS, RECOMMENDED, higher_cost, suggestions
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
