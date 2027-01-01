"""Offline coverage of cost hints and editable suggestions."""

import unittest

from alx.models import MODELS, higher_cost, suggestions
from alx.profiles import PROFILE_DEFAULTS


class ModelTests(unittest.TestCase):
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
