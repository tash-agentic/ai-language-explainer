# Architecture & Subsystem Invariants (`ai-language-explainer`)

Deep technical reference for `tash-agentic/ai-language-explainer`. Loaded on demand via `AGENTS.md`.

## 1. Repository Boundaries
- Keep the installed package ID `tash_ai_language_explainer` stable. Anki uses numeric directory names for AnkiWeb updates. `375742312` belongs to the original add-on and is only a migration and conflict identifier.
- Use public releases from `tash-agentic/ai-language-explainer`. Match the release tag, archive filename, `version` and Anki's `human_version`. See the README for the release procedure.
- Keep the compact Kioku control above the answer controls in normal document flow. Preserve the generation bridge and remeasure the bottom bar on expansion and collapse.

## 2. Key File Map

| Path | Responsibility |
|---|---|
| `AGENTS.md` | Tier-1 operating rules, commands, and Routing Index (`<=150` lines) |
| `.agents/HANDOFF.md` | Tier-4 ephemeral session state and write-ahead `[?]` queue (`<=120` lines) |
| `tests/test_repo_invariants.py` | Tier-3 deterministic governance guardrails |
| `alx/reviewer.py` | Kioku reviewer controls and Anki webview bridge |
| `alx/updates.py` | Release selection, confirmation, download checks and Anki installer handoff |
| `tools/build_addon.py` | Explicit runtime file list and reproducible archive build |
| `tests/test_build_addon.py`, `tests/test_updates.py` | Offline package and release tests |
