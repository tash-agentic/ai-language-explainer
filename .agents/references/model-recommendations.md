# Choosing models for language review

Last catalog review 2027-01-01. The ordered catalog and recommendation captions in `alx/models.py` are the source of truth. This is a curated starting point based on provider documentation and the add-on's prompt. It is not a benchmark. No paid model calls were made to rank these models.

## The job

A learner has just revealed a card. They know the word and sentence, but need to understand the intended sense *here*. The result should use simpler language than the source, match the requested language and register, and sound natural when read by text-to-speech. A frequent request is a short Japanese-only explanation without furigana, an English gloss, a greeting or a long preamble. Other profiles may ask for different languages and formats. Long waits are disruptive during review. Small per-card costs can add up in a batch.

## Current shortlist

| Provider | Everyday choices | Other useful roles |
| --- | --- | --- |
| OpenAI | GPT-6 Luna for short or repeated requests, GPT-5.4 mini for compact structured prompts | GPT-6.1 Terra for natural rewrites, GPT-6.2 Sol for nuanced context |
| Gemini | 3.8 Flash for sense selection, 3.5 Flash-Lite for concise batch definitions | Stay within models that support the add-on's generateContent endpoint |
| Claude | Haiku 5.5 for quick explanations | Sonnet 5.6 for constrained prose, Opus 5.6 for unusually subtle register or idioms |

Each entry should have a distinct use. The cost toggle can hide part of this shortlist. It is fine for the intersection to be small. Never silently substitute the first visible ID. A saved model can remain useful even when missing from today's suggestions.

## Refresh procedure

1. Check the official [OpenAI catalog](https://developers.openai.com/api/docs/models) and [deprecations](https://developers.openai.com/api/docs/deprecations), [Gemini models](https://ai.google.dev/gemini-api/docs/models) and [retirements](https://ai.google.dev/gemini-api/docs/deprecations), and [Claude models](https://platform.claude.com/docs/en/models/overview) and [pricing](https://platform.claude.com/docs/en/about-claude/pricing). Verify text output and compatibility with the actual requests in `alx/providers.py`. Account availability varies.
2. Keep one canonical ID per equivalent variant. Exclude dated duplicates, redirected or deprecated families, fine-tunes of unknown quality, and specialists for code, tools, search or media. A newer model number alone is insufficient evidence to remove an older option. Retain useful alternatives for quality, latency or access. Avoid declaring a model faster or better without comparable evidence.
3. Review examples such as 橋を渡る versus 箸を使う, 彼は顔が広い (social connections), and a French learner asking for the meaning of *poser un lapin*. Include an ambiguous spelling such as 生 with an extra reading field. Check whether the response picks the right sense, uses level-appropriate vocabulary, respects the requested language and length, and reads smoothly aloud. If authorized to benchmark, use synthetic inputs, repeat across profiles and record latency and cost alongside errors. Never spend API credits or send private cards for routine checks.
4. Update `MODELS`, `RECOMMENDED` and the short learner-facing captions together. Keep pricing heuristics independent. Default IDs in `alx/profiles.py` must work with both filters enabled. Check saved IDs and manual entry with both filters on and off, including after fetching models and switching profiles.
5. Run the model, settings and full offline tests. Check all five pages at narrow and desktop widths with large text, long IDs, extra inputs and both themes. Confirm that the prompt field menu inserts the exact placeholder. Update this note's date and rationale when the shortlist changes.
