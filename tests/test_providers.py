"""Offline tests for OpenAI, Anthropic, and Gemini text adapters."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

from alx import providers

ROOT = Path(__file__).resolve().parents[1]
SECRET = "sk-test-secret-do-not-leak"
PROMPT = "Explain 猫 in this sentence."


def _json_bytes(payload) -> bytes:
    return json.dumps(payload).encode("utf-8")


class _FakeResponse:
    def __init__(self, payload, status=200, url="https://api.openai.com/v1/responses"):
        self.status = status
        self._raw = payload if isinstance(payload, bytes) else _json_bytes(payload)
        self._url = url

    def read(self, size=-1):
        if size is None or size < 0:
            return self._raw
        return self._raw[:size]

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class ProviderAdapterTests(unittest.TestCase):
    def test_importable_without_aqt_or_requests(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.modules['aqt'] = None; sys.modules['requests'] = None; "
                "import alx.providers as providers; print(','.join(providers.PROVIDERS))",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "openai,anthropic,gemini")
        self.assertNotIn("aqt", providers.__dict__)
        self.assertNotIn("requests", providers.__dict__)

    def test_missing_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            providers.generate_text("openai", "", "gpt-4.1", PROMPT)
        with self.assertRaises(ValueError):
            providers.generate_text("openai", SECRET, "", PROMPT)
        with self.assertRaises(ValueError):
            providers.generate_text("openai", SECRET, "gpt-4.1", "  ")
        with self.assertRaises(ValueError):
            providers.generate_text("", SECRET, "gpt-4.1", PROMPT)
        with self.assertRaises(ValueError):
            providers.generate_text("openai", SECRET, "gpt-4.1", None)
        with self.assertRaises(ValueError):
            providers.list_models("openai", " ")

    def test_unknown_provider_raises_value_error(self):
        with self.assertRaises(ValueError):
            providers.generate_text("cohere", SECRET, "command", PROMPT)
        with self.assertRaises(ValueError):
            providers.list_models("azure", SECRET)

    def test_unsafe_model_ids_are_rejected(self):
        for model in ("../secret", "gpt-4.1/../../x", "gpt 4.1", "gpt-4.1?x=1", "models/../x"):
            with self.subTest(model=model):
                with self.assertRaises(ValueError):
                    providers.generate_text("gemini", SECRET, model, PROMPT)

    def test_truncated_explanations_do_not_count_as_success(self):
        for provider, response in (
            ("openai", {"status": "incomplete", "output": [{"content": [{"type": "output_text", "text": "partial"}]}]}),
            ("anthropic", {"stop_reason": "max_tokens", "content": [{"type": "text", "text": "partial"}]}),
            ("gemini", {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "partial"}]}}]}),
        ):
            with self.subTest(provider=provider), patch.object(providers, "_http", return_value=response):
                with self.assertRaisesRegex(RuntimeError, "incomplete"):
                    providers.generate_text(provider, SECRET, "custom", PROMPT)

    def test_openai_modern_model_uses_responses(self):
        captured = {}

        def fake_http(method, url, headers, body):
            captured.update(method=method, url=url, headers=headers, body=body)
            return {
                "status": "completed",
                "output": [{
                    "type": "message",
                    "content": [{"type": "output_text", "text": "A cat."}],
                }],
            }

        with patch.object(providers, "_http", side_effect=fake_http):
            text = providers.generate_text("openai", SECRET, "gpt-4.1", PROMPT)
        self.assertEqual(text, "A cat.")
        self.assertEqual(captured["url"], providers.OPENAI_RESPONSES_URL)
        self.assertEqual(captured["body"]["model"], "gpt-4.1")
        self.assertEqual(captured["body"]["input"], PROMPT)
        self.assertIs(captured["body"]["store"], False)
        self.assertEqual(captured["headers"]["Authorization"], f"Bearer {SECRET}")

    def test_openai_legacy_chat_model_uses_chat_completions(self):
        captured = {}

        def fake_http(method, url, headers, body):
            captured.update(url=url, body=body)
            return {"choices": [{"message": {"content": "Legacy cat."}, "finish_reason": "stop"}]}

        with patch.object(providers, "_http", side_effect=fake_http):
            text = providers.generate_text("OpenAI", SECRET, "gpt-4-0613", PROMPT)
        self.assertEqual(text, "Legacy cat.")
        self.assertEqual(captured["url"], providers.OPENAI_CHAT_URL)
        self.assertEqual(captured["body"]["messages"][0]["content"], PROMPT)

    def test_openai_falls_back_from_responses_to_chat(self):
        calls = []

        def fake_http(method, url, headers, body):
            calls.append(url)
            if url == providers.OPENAI_RESPONSES_URL:
                raise providers._HttpStatus(404, {
                    "error": {"message": "This model is not supported in the v1/responses endpoint. Use v1/chat/completions."}
                })
            return {"choices": [{"message": {"content": [{"type": "text", "text": "Chat fallback"}]}}]}

        with patch.object(providers, "_http", side_effect=fake_http):
            text = providers.generate_text("openai", SECRET, "custom-chat-only", PROMPT)
        self.assertEqual(text, "Chat fallback")
        self.assertEqual(calls, [providers.OPENAI_RESPONSES_URL, providers.OPENAI_CHAT_URL])

    def test_openai_falls_back_from_chat_to_responses(self):
        calls = []

        def fake_http(method, url, headers, body):
            calls.append(url)
            if url == providers.OPENAI_CHAT_URL:
                raise providers._HttpStatus(404, {
                    "error": {"message": "This model is only supported in v1/responses and not in v1/chat/completions."}
                })
            return {
                "output": [{"type": "message", "content": [{"type": "output_text", "text": "Responses fallback"}]}],
            }

        with patch.object(providers, "_http", side_effect=fake_http):
            text = providers.generate_text("openai", SECRET, "gpt-4", PROMPT)
        self.assertEqual(text, "Responses fallback")
        self.assertEqual(calls, [providers.OPENAI_CHAT_URL, providers.OPENAI_RESPONSES_URL])

    def test_anthropic_messages_extracts_text_blocks(self):
        captured = {}

        def fake_http(method, url, headers, body):
            captured.update(url=url, headers=headers, body=body)
            return {
                "content": [
                    {"type": "thinking", "thinking": "hidden"},
                    {"type": "text", "text": "Claude says cat."},
                ],
                "stop_reason": "end_turn",
            }

        with patch.object(providers, "_http", side_effect=fake_http):
            text = providers.generate_text("anthropic", SECRET, "claude-sonnet-4-5", PROMPT)
        self.assertEqual(text, "Claude says cat.")
        self.assertEqual(captured["url"], providers.ANTHROPIC_MESSAGES_URL)
        self.assertEqual(captured["headers"]["x-api-key"], SECRET)
        self.assertEqual(captured["headers"]["anthropic-version"], providers.ANTHROPIC_VERSION)
        self.assertEqual(captured["body"]["max_tokens"], providers.ANTHROPIC_MAX_TOKENS)
        self.assertEqual(captured["body"]["messages"][0]["role"], "user")

    def test_gemini_generate_content_uses_header_auth(self):
        captured = {}

        def fake_http(method, url, headers, body):
            captured.update(url=url, headers=headers, body=body)
            return {
                "candidates": [{
                    "finishReason": "STOP",
                    "content": {"parts": [{"thought": True, "text": "plan"}, {"text": "Gemini cat."}]},
                }],
            }

        with patch.object(providers, "_http", side_effect=fake_http):
            text = providers.generate_text("gemini", SECRET, "models/gemini-2.5-flash", PROMPT)
        self.assertEqual(text, "Gemini cat.")
        self.assertEqual(
            captured["url"],
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
        )
        self.assertNotIn(SECRET, captured["url"])
        self.assertEqual(captured["headers"]["x-goog-api-key"], SECRET)
        self.assertEqual(captured["body"]["contents"][0]["parts"][0]["text"], PROMPT)

    def test_custom_model_ids_are_accepted(self):
        def fake_http(method, url, headers, body):
            return {
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}],
            }

        with patch.object(providers, "_http", side_effect=fake_http):
            text = providers.generate_text(
                "openai", SECRET, "ft:gpt-4.1:org:custom:abc123", PROMPT
            )
        self.assertEqual(text, "ok")

    def test_empty_and_blocked_responses_raise_runtime_error(self):
        cases = [
            ("openai", "gpt-4.1", {"status": "completed", "output": []}),
            ("openai", "gpt-4.1", {
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}],
            }),
            ("openai", "gpt-4-0613", {"choices": [{"finish_reason": "content_filter", "message": {"content": ""}}]}),
            ("anthropic", "claude-sonnet-4-5", {"content": [], "stop_reason": "end_turn"}),
            ("anthropic", "claude-sonnet-4-5", {"content": [{"type": "text", "text": "x"}], "stop_reason": "refusal"}),
            ("gemini", "gemini-2.5-flash", {"promptFeedback": {"blockReason": "SAFETY"}}),
            ("gemini", "gemini-2.5-flash", {
                "candidates": [{"finishReason": "SAFETY", "content": {"parts": [{"text": "no"}]}}],
            }),
        ]
        for provider, model, payload in cases:
            with self.subTest(provider=provider, payload=payload):
                with patch.object(providers, "_http", return_value=payload):
                    with self.assertRaises(RuntimeError):
                        providers.generate_text(provider, SECRET, model, PROMPT)

    def test_http_errors_omit_keys_bodies_and_prompts(self):
        leaked = {
            "error": {
                "message": f"bad key {SECRET} prompt {PROMPT} raw-body-marker",
            }
        }

        def fake_http(method, url, headers, body):
            raise providers._HttpStatus(401, leaked)

        with patch.object(providers, "_http", side_effect=fake_http):
            with self.assertRaises(RuntimeError) as raised:
                providers.generate_text("anthropic", SECRET, "claude-sonnet-4-5", PROMPT)
        message = str(raised.exception)
        self.assertIn("HTTP 401", message)
        self.assertNotIn(SECRET, message)
        self.assertNotIn(PROMPT, message)
        self.assertNotIn("raw-body-marker", message)

    def test_network_failures_raise_runtime_error(self):
        with patch.object(providers, "_http", side_effect=RuntimeError("Provider network request failed")):
            with self.assertRaises(RuntimeError):
                providers.generate_text("gemini", SECRET, "gemini-2.5-flash", PROMPT)

    def test_list_openai_models_paginates_and_filters_non_text(self):
        pages = [
            {
                "data": [
                    {"id": "gpt-4.1"},
                    {"id": "text-embedding-3-small"},
                    {"id": "whisper-1"},
                    {"id": "gpt-4o-mini-tts"},
                ],
                "has_more": True,
                "last_id": "gpt-4o-mini-tts",
            },
            {
                "data": [
                    {"id": "o3-mini"},
                    {"id": "dall-e-3"},
                    {"id": "gpt-4.1"},
                    {"id": "omni-moderation-latest"},
                ],
                "has_more": False,
                "last_id": "omni-moderation-latest",
            },
        ]
        urls = []

        def fake_http(method, url, headers, body):
            urls.append(url)
            self.assertEqual(method, "GET")
            self.assertIsNone(body)
            return pages[len(urls) - 1]

        with patch.object(providers, "_http", side_effect=fake_http):
            models = providers.list_models("openai", SECRET)
        self.assertEqual(models, ["gpt-4.1", "o3-mini"])
        self.assertTrue(urls[0].startswith(providers.OPENAI_MODELS_URL))
        self.assertIn("after=gpt-4o-mini-tts", urls[1])
        self.assertNotIn(SECRET, "".join(urls))

    def test_list_anthropic_models_paginates(self):
        pages = [
            {
                "data": [
                    {"id": "claude-opus-4-6", "lifecycle": "active"},
                    {"id": "claude-2.0", "lifecycle": "retired"},
                ],
                "has_more": True,
                "last_id": "claude-2.0",
            },
            {
                "data": [{"id": "claude-sonnet-4-5", "lifecycle": "deprecated"}],
                "has_more": False,
                "last_id": "claude-sonnet-4-5",
            },
        ]
        urls = []

        def fake_http(method, url, headers, body):
            urls.append(url)
            self.assertEqual(headers["x-api-key"], SECRET)
            return pages[len(urls) - 1]

        with patch.object(providers, "_http", side_effect=fake_http):
            models = providers.list_models("anthropic", SECRET)
        self.assertEqual(models, ["claude-opus-4-6", "claude-sonnet-4-5"])
        self.assertIn("after_id=claude-2.0", urls[1])

    def test_list_gemini_models_keeps_generate_content_text_models(self):
        pages = [
            {
                "models": [
                    {
                        "name": "models/gemini-2.5-flash",
                        "baseModelId": "gemini-2.5-flash",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/text-embedding-004",
                        "baseModelId": "text-embedding-004",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                    {
                        "name": "models/imagen-3.0-generate-002",
                        "baseModelId": "imagen-3.0-generate-002",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                ],
                "nextPageToken": "page-2",
            },
            {
                "models": [
                    {
                        "name": "models/gemini-2.5-pro",
                        "supportedGenerationMethods": ["generateContent", "countTokens"],
                    },
                    {
                        "name": "models/veo-3.0-generate-preview",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                ],
            },
        ]
        urls = []

        def fake_http(method, url, headers, body):
            urls.append(url)
            self.assertEqual(headers["x-goog-api-key"], SECRET)
            self.assertNotIn("key=", url)
            return pages[len(urls) - 1]

        with patch.object(providers, "_http", side_effect=fake_http):
            models = providers.list_models("gemini", SECRET)
        self.assertEqual(models, ["gemini-2.5-flash", "gemini-2.5-pro"])
        self.assertIn("pageToken=page-2", urls[1])

    def test_http_layer_sends_timeout_and_rejects_redirects(self):
        redirect = urllib.error.HTTPError(
            providers.OPENAI_RESPONSES_URL,
            302,
            "Found",
            {"Location": "https://evil.example/steal"},
            io.BytesIO(b""),
        )
        opener = Mock()
        opener.open.side_effect = redirect
        with patch.object(providers, "_OPENER", opener):
            with self.assertRaises(RuntimeError) as raised:
                providers.generate_text("openai", SECRET, "gpt-4.1", PROMPT)
        self.assertIn("redirect", str(raised.exception).lower())
        self.assertEqual(opener.open.call_count, 1)
        request = opener.open.call_args.args[0]
        self.assertEqual(opener.open.call_args.kwargs.get("timeout"), providers.TIMEOUT_SECONDS)
        self.assertEqual(request.full_url, providers.OPENAI_RESPONSES_URL)
        self.assertNotIn("evil.example", request.full_url)
        self.assertNotIn(SECRET, str(raised.exception))

    def test_http_layer_success_and_auth_error_without_body_leak(self):
        success = _FakeResponse({
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "Hello"}]}],
        })
        opener = Mock()
        opener.open.return_value = success
        with patch.object(providers, "_OPENER", opener):
            text = providers.generate_text("openai", SECRET, "gpt-4.1", PROMPT)
        self.assertEqual(text, "Hello")

        error = urllib.error.HTTPError(
            providers.OPENAI_RESPONSES_URL,
            403,
            "Forbidden",
            {},
            io.BytesIO(_json_bytes({"error": {"message": f"denied {SECRET} {PROMPT}"}})),
        )
        opener.open.side_effect = error
        opener.open.return_value = None
        with patch.object(providers, "_OPENER", opener):
            with self.assertRaises(RuntimeError) as raised:
                providers.generate_text("openai", SECRET, "gpt-4.1", PROMPT)
        message = str(raised.exception)
        self.assertIn("HTTP 403", message)
        self.assertNotIn(SECRET, message)
        self.assertNotIn(PROMPT, message)

    def test_untrusted_endpoint_is_refused(self):
        with self.assertRaises(RuntimeError):
            providers._http("GET", "https://evil.example/v1/models", {}, None)
        with self.assertRaises(RuntimeError):
            providers._http("GET", "http://api.openai.com/v1/models", {}, None)


if __name__ == "__main__":
    unittest.main()
