"""Offline prompt rendering and note-processing tests with mocked Anki I/O."""

from __future__ import annotations

import importlib
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alx.prompts import render_prompt, validate_extra_fields

ROOT = Path(__file__).resolve().parents[1]
SECRET_OPENAI = "sk-test-openai-secret-do-not-leak"
SECRET_GEMINI = "gem-test-gemini-secret-do-not-leak"
SECRET_ANTHROPIC = "ant-test-anthropic-secret-do-not-leak"
PROMPT_TOKEN = "PROMPT_TOKEN_SHOULD_NOT_BE_LOGGED"
_MISSING = object()
_STUBBED_MODULES = (
    "aqt",
    "alx.config",
    "alx.logging",
    "alx.processing",
)


def _base_config(**overrides):
    config = {
        "note_type": "Mining",
        "word_field": "Word",
        "sentence_field": "Sentence",
        "explanation_field": "Explanation",
        "explanation_audio_field": "Audio",
        "extra_fields": [],
        "text_provider": "openai",
        "openai_key": SECRET_OPENAI,
        "gemini_key": SECRET_GEMINI,
        "anthropic_key": SECRET_ANTHROPIC,
        "openai_model": "gpt-4.1",
        "gemini_model": "gemini-2.5-flash",
        "anthropic_model": "claude-sonnet-4-6",
        "gpt_prompt": (
            PROMPT_TOKEN + " Explain {word} in {sentence}.{definition}"
        ),
        "tts_engine": "VoiceVox",
        "disable_text_generation": False,
        "disable_audio": False,
        "aivisspeech_style_id": None,
        "voicevox_style_id": 3,
    }
    config.update(overrides)
    return config


class FakeNote(dict):
    def __init__(self, fields, note_id=7):
        super().__init__(fields)
        self.id = note_id
        self.flush_calls = 0

    def flush(self):
        self.flush_calls += 1


class PromptRenderTests(unittest.TestCase):
    def test_prompts_importable_without_aqt_or_requests(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.modules['aqt'] = None; sys.modules['requests'] = None; "
                "import alx.prompts as prompts; print(prompts.render_prompt.__name__)",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "render_prompt")

    def test_renders_word_sentence_legacy_definition_and_escaped_braces(self):
        note = FakeNote({"Word": "猫", "Sentence": "猫がいる"})
        rendered = render_prompt(
            {
                "word_field": "Word",
                "sentence_field": "Sentence",
                "gpt_prompt": "Word={word}; Sentence={sentence}; Def={definition}; {{keep}}",
            },
            note,
        )
        self.assertEqual(rendered, "Word=猫; Sentence=猫がいる; Def=; {keep}")

    def test_renders_extra_alias_from_configured_field(self):
        note = FakeNote({"Word": "猫", "Sentence": "猫がいる", "Notes": "a pet"})
        rendered = render_prompt(
            {
                "word_field": "Word",
                "sentence_field": "Sentence",
                "extra_fields": [{"alias": "context", "field": "Notes"}],
                "gpt_prompt": "{word} / {context}",
            },
            note,
        )
        self.assertEqual(rendered, "猫 / a pet")

    def test_missing_prompt_reference_is_rejected_without_note_text(self):
        note = FakeNote({"Word": "秘密の単語", "Sentence": "秘密の文"})
        with self.assertRaises(ValueError) as raised:
            render_prompt(
                {
                    "word_field": "Word",
                    "sentence_field": "Sentence",
                    "gpt_prompt": "Use {context} for {word}",
                },
                note,
            )
        message = str(raised.exception)
        self.assertIn("{context}", message)
        self.assertNotIn("秘密の単語", message)
        self.assertNotIn("秘密の文", message)

    def test_validate_extra_fields_rejects_invalid_duplicate_and_reserved_aliases(self):
        validate_extra_fields([])
        validate_extra_fields([{"alias": "context", "field": "Notes"}])

        with self.assertRaises(ValueError) as invalid:
            validate_extra_fields([{"alias": "not-valid", "field": "Notes"}])
        self.assertIn("not valid", str(invalid.exception))

        with self.assertRaises(ValueError) as duplicate:
            validate_extra_fields([
                {"alias": "context", "field": "Notes"},
                {"alias": "context", "field": "Hint"},
            ])
        self.assertIn("duplicated", str(duplicate.exception))

        for reserved in ("word", "sentence", "definition"):
            with self.assertRaises(ValueError) as reserved_error:
                validate_extra_fields([{"alias": reserved, "field": "Notes"}])
            self.assertIn("reserved", str(reserved_error.exception))

    def test_unmatched_braces_and_invalid_placeholders_are_rejected(self):
        note = FakeNote({"Word": "猫", "Sentence": "文"})
        config = {
            "word_field": "Word",
            "sentence_field": "Sentence",
            "gpt_prompt": "Broken {word",
        }
        with self.assertRaises(ValueError) as unmatched:
            render_prompt(config, note)
        self.assertIn("braces", str(unmatched.exception).lower())

        config["gpt_prompt"] = "Broken {word.attr}"
        with self.assertRaises(ValueError) as invalid:
            render_prompt(config, note)
        self.assertIn("invalid placeholder", str(invalid.exception))


class ProcessingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_modules = {
            name: sys.modules.get(name, _MISSING) for name in _STUBBED_MODULES
        }
        cls.logs = []
        sys.modules["aqt"] = SimpleNamespace(mw=SimpleNamespace())
        sys.modules["alx.config"] = SimpleNamespace(CONFIG=_base_config())
        sys.modules["alx.logging"] = SimpleNamespace(
            debug_log=lambda message: cls.logs.append(str(message))
        )
        sys.modules.pop("alx.processing", None)
        cls.processing = importlib.import_module("alx.processing")

    @classmethod
    def tearDownClass(cls):
        for name, module in cls._saved_modules.items():
            if module is _MISSING:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def setUp(self):
        self.logs = type(self).logs
        self.logs.clear()
        self.processing.CONFIG.clear()
        self.processing.CONFIG.update(_base_config())
        self.generate_text = Mock(return_value="generated explanation")
        self.generate_audio = Mock(return_value="[sound:clip.mp3]")
        self._text_patch = patch.object(
            self.processing, "provider_generate_text", self.generate_text
        )
        self._audio_patch = patch.object(
            self.processing, "_backend_generate_audio", self.generate_audio
        )
        self._text_patch.start()
        self._audio_patch.start()

    def tearDown(self):
        self._text_patch.stop()
        self._audio_patch.stop()

    def _note(self, **fields):
        values = {
            "Word": "猫",
            "Sentence": "猫がいる",
            "Explanation": "",
            "Audio": "",
        }
        values.update(fields)
        return FakeNote(values)

    def _assert_logs_are_safe(self):
        joined = "\n".join(self.logs)
        for secret in (SECRET_OPENAI, SECRET_GEMINI, SECRET_ANTHROPIC, PROMPT_TOKEN):
            self.assertNotIn(secret, joined)
        self.assertNotIn(SECRET_OPENAI[:10], joined)
        self.assertNotIn("Explain 猫", joined)

    def test_processing_uses_providers_generate_text(self):
        from alx.providers import generate_text

        source = (ROOT / "alx" / "processing.py").read_text(encoding="utf-8")
        self.assertIn("from .providers import generate_text", source)
        self.assertIs(self.processing.generate_text, generate_text)

    def test_openai_text_generation_uses_legacy_default_provider(self):
        self.processing.CONFIG.pop("text_provider", None)
        note = self._note()
        ok, message = self.processing.process_note(note, True, False, False, False)
        self.assertTrue(ok, message)
        self.generate_text.assert_called_once()
        provider, api_key, model, prompt = self.generate_text.call_args[0]
        self.assertEqual(provider, "openai")
        self.assertEqual(api_key, SECRET_OPENAI)
        self.assertEqual(model, "gpt-4.1")
        self.assertIn("猫", prompt)
        self.assertEqual(note["Explanation"], "generated explanation")
        self.assertEqual(note.flush_calls, 1)
        self.generate_audio.assert_not_called()
        self._assert_logs_are_safe()

    def test_gemini_and_anthropic_use_their_own_keys_and_models(self):
        for provider, key, model in (
            ("gemini", SECRET_GEMINI, "gemini-2.5-flash"),
            ("anthropic", SECRET_ANTHROPIC, "claude-sonnet-4-6"),
        ):
            with self.subTest(provider=provider):
                self.generate_text.reset_mock()
                self.processing.CONFIG.update({
                    "text_provider": provider,
                    "openai_key": "",
                })
                note = self._note()
                ok, message = self.processing.process_note(note, True, False, False, False)
                self.assertTrue(ok, message)
                called_provider, api_key, called_model, _prompt = self.generate_text.call_args[0]
                self.assertEqual(called_provider, provider)
                self.assertEqual(api_key, key)
                self.assertEqual(called_model, model)
                self.assertEqual(note["Explanation"], "generated explanation")
                self._assert_logs_are_safe()

    def test_switch_during_generation_cannot_redirect_output(self):
        def switch(*args):
            self.processing.CONFIG.update(explanation_field="Unrelated", tts_engine="OpenAI TTS")
            return "generated"
        self.generate_text.side_effect = switch
        note = self._note(Unrelated="original")
        ok, message = self.processing.process_note(note, True, True, False, False)
        self.assertTrue(ok, message)
        self.assertEqual(note["Unrelated"], "original")
        self.assertEqual(note["Explanation"], "generated")
        self.assertEqual(self.generate_audio.call_args.kwargs["settings"]["tts_engine"], "VoiceVox")

    def test_only_mapped_outputs_are_written(self):
        note = self._note(explanation="separate", explanationAudio="original")
        ok, message = self.processing.process_note(note, True, True, False, False)
        self.assertTrue(ok, message)
        self.assertEqual(note["explanation"], "separate")
        self.assertEqual(note["explanationAudio"], "original")
        self.assertEqual(note["Explanation"], "generated explanation")
        self.assertEqual(note["Audio"], "[sound:clip.mp3]")
        self.assertEqual(self.generate_audio.call_args.args[0], "")

    def test_legacy_text_only_profile_with_matching_unused_audio_target(self):
        self.processing.CONFIG.update(disable_audio=True, explanation_audio_field="Explanation")
        note = self._note()
        ok, message = self.processing.process_note(note, True, True, False, False)
        self.assertTrue(ok, message)
        self.assertEqual(note["Explanation"], "generated explanation")
        self.generate_audio.assert_not_called()

    def test_legacy_audio_only_profile_never_reads_sound_tag_as_text(self):
        self.processing.CONFIG.update(disable_text_generation=True, explanation_field="Audio")
        note = self._note(Audio="[sound:old.mp3]")
        ok, message = self.processing.process_note(note, False, True, False, True)
        self.assertTrue(ok, message)
        self.assertEqual(self.generate_audio.call_args.args[1], note["Word"])
        self.assertEqual(note["Audio"], "[sound:clip.mp3]")
        self.generate_text.assert_not_called()

    def test_invalid_destinations_block_generation_before_charging(self):
        for target in ("", "Missing", "Word", "Sentence", "Audio", "Context"):
            with self.subTest(target=target):
                self.processing.CONFIG.update(explanation_field=target,
                                              extra_fields=[{"alias": "ctx", "field": "Context"}])
                note = self._note(Context="original")
                ok, _ = self.processing.process_note(note, True, True, True, True)
                self.assertFalse(ok)
                self.assertEqual(note.flush_calls, 0)
                self.generate_text.assert_not_called()
                self.generate_audio.assert_not_called()

    def test_audio_replacement_failure_keeps_original(self):
        self.generate_audio.return_value = None
        note = self._note(Audio="[sound:original.mp3]")
        ok, _ = self.processing.process_note(note, False, True, False, True)
        self.assertFalse(ok)
        self.assertEqual(note["Audio"], "[sound:original.mp3]")

    def test_failed_provider_does_not_overwrite_existing_explanation(self):
        self.generate_text.side_effect = RuntimeError("provider down")
        note = self._note(Explanation="keep me")
        ok, message = self.processing.process_note(note, True, False, True, False)
        self.assertFalse(ok)
        self.assertIn("provider down", message)
        self.assertEqual(note["Explanation"], "keep me")
        self.assertEqual(note.flush_calls, 0)
        self._assert_logs_are_safe()

    def test_invalid_extra_fields_fail_only_when_generating_text(self):
        self.processing.CONFIG["extra_fields"] = [{"alias": "word", "field": "Notes"}]
        note = self._note(Explanation="already there")
        ok, message = self.processing.process_note(note, True, False, True, False)
        self.assertFalse(ok)
        self.assertIn("reserved", message)
        self.assertEqual(note["Explanation"], "already there")
        self.generate_text.assert_not_called()

        audio_note = self._note(Explanation="spoken text")
        ok, message = self.processing.process_note(audio_note, False, True, False, False)
        self.assertTrue(ok, message)
        self.generate_audio.assert_called_once()
        self.assertEqual(audio_note["Audio"], "[sound:clip.mp3]")

    def test_local_tts_audio_only_does_not_require_openai_key(self):
        self.processing.CONFIG["openai_key"] = ""
        self.processing.CONFIG["tts_engine"] = "VoiceVox"
        note = self._note(Explanation="existing explanation")
        ok, message = self.processing.process_note(note, False, True, False, False)
        self.assertTrue(ok, message)
        self.generate_text.assert_not_called()
        self.generate_audio.assert_called_once()
        api_key, text = self.generate_audio.call_args[0][:2]
        self.assertEqual(api_key, "")
        self.assertEqual(text, "existing explanation")
        self.assertEqual(note["Audio"], "[sound:clip.mp3]")

    def test_openai_tts_requires_openai_key_and_passes_only_that_key(self):
        self.processing.CONFIG["tts_engine"] = "OpenAI TTS"
        self.processing.CONFIG["text_provider"] = "gemini"
        note = self._note()
        ok, message = self.processing.process_note(note, True, True, False, False)
        self.assertTrue(ok, message)
        self.generate_audio.assert_called_once()
        self.assertEqual(self.generate_audio.call_args[0][0], SECRET_OPENAI)

        self.generate_audio.reset_mock()
        self.processing.CONFIG["openai_key"] = ""
        blocked = self._note()
        ok, message = self.processing.process_note(blocked, False, True, False, False)
        self.assertFalse(ok)
        self.assertIn("OpenAI TTS", message)
        self.generate_audio.assert_not_called()
        self.assertEqual(blocked["Audio"], "")
        self.assertEqual(blocked.flush_calls, 0)

    def test_audio_failure_keeps_existing_placeholder_behavior(self):
        self.generate_audio.return_value = None
        note = self._note(Explanation="existing explanation")
        ok, message = self.processing.process_note(note, False, True, False, False)
        self.assertFalse(ok)
        self.assertIn("audio generation failed", message)
        self.assertEqual(note["Audio"], "[Audio generation failed]")
        self.assertEqual(note.flush_calls, 1)

    def test_missing_credentials_are_provider_aware(self):
        gemini_config = _base_config(text_provider="gemini", openai_key="")
        self.assertIsNone(
            self.processing.missing_credentials_message(
                needs_text=True, needs_audio=False, config=gemini_config
            )
        )
        self.assertIsNone(
            self.processing.missing_credentials_message(
                needs_text=False,
                needs_audio=True,
                config=_base_config(openai_key="", tts_engine="AivisSpeech"),
            )
        )
        openai_tts_error = self.processing.missing_credentials_message(
            needs_text=False,
            needs_audio=True,
            config=_base_config(openai_key="", tts_engine="OpenAI TTS"),
        )
        self.assertIn("OpenAI TTS", openai_tts_error)

    def test_menu_batch_gate_is_not_openai_only(self):
        source = (ROOT / "alx" / "menu.py").read_text(encoding="utf-8")
        self.assertNotIn('if not CONFIG["openai_key"]', source)
        self.assertIn("missing_credentials_message", source)
        self.assertIn("process_note", source)

    def test_reasoning_level_is_forwarded_per_provider_and_omitted_when_default(self):
        for provider, model, level in (
            ("openai", "gpt-6.3-astra", "xhigh"),
            ("gemini", "gemini-3.8-flash", "high"),
            ("anthropic", "claude-opus-5-6", "max"),
        ):
            with self.subTest(provider=provider, level=level):
                self.generate_text.reset_mock()
                self.processing.CONFIG.update({
                    "text_provider": provider,
                    f"{provider}_model": model,
                    f"{provider}_reasoning_level": level,
                })
                note = self._note()
                ok, message = self.processing.process_note(note, True, False, False, False)
                self.assertTrue(ok, message)
                self.assertEqual(
                    self.generate_text.call_args.kwargs.get("reasoning_level"),
                    level,
                )

        self.generate_text.reset_mock()
        self.processing.CONFIG.update({
            "text_provider": "openai",
            "openai_model": "gpt-6-luna",
            "openai_reasoning_level": "default",
        })
        note = self._note()
        ok, message = self.processing.process_note(note, True, False, False, False)
        self.assertTrue(ok, message)
        self.assertNotIn("reasoning_level", self.generate_text.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
