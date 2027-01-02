# Architecture & Subsystem Invariants (`ai-language-explainer`)

Deep technical reference for `tash-agentic/ai-language-explainer`. Loaded on demand via `AGENTS.md`.

## 1. Repository Boundaries
- Keep the installed package ID `tash_ai_language_explainer` stable. Anki uses numeric directory names for AnkiWeb updates. `375742312` belongs to the original add-on and is only a migration and conflict identifier.
- Use public releases from `tash-agentic/ai-language-explainer`. Match the release tag, archive filename, `version` and Anki's `human_version`. See the README for the release procedure.
- Open the same Settings dialog from **Tools > AI Language Explainer (tash) > Settings** and from **Tools > Add-ons > AI Language Explainer (tash) > Config**. Show the installed version in Settings.
- Persist `update_channel` as `stable` or `nightly` (migrating legacy `beta` to `nightly`). Treat missing or invalid values as `stable`, including upgrades. Follow the saved channel for automatic and manual checks, independent of the installed version string. Stable offers newer stable releases. Nightly is an explicit testing opt-in and offers newer nightly or stable releases. Offer only a newer version. Require user confirmation before install.
- Keep the compact Kioku control above the answer controls in normal document flow. Remeasure after insertion. One tap fills missing enabled outputs. Existing outputs require explicit replacement consent.
- Keep credentials, cost filtering and release channel at the top level. Whitelist profile keys, load legacy flat settings into Default and only commit profile edits on Save. Preserve the shared CONFIG object for existing imports.
- Profile export/import uses versioned JSON format `tash_ai_language_explainer.profile` (schema v1, `.alx-profile.json`), exports and imports only allowlisted profile keys (never API keys or shared top-level settings), validates imported values strictly, and keeps imported profiles uncommitted until Save.
- Route batch and review through the same prompt and provider code. Validate output mappings before generation. Preserve manually entered model IDs across refreshes and profile switches.

## 2. Key File Map

| Path | Responsibility |
|---|---|
| `AGENTS.md` | Tier-1 operating rules, commands, and Routing Index (`<=150` lines) |
| `.agents/HANDOFF.md` | Tier-4 ephemeral session state and write-ahead `[?]` queue (`<=120` lines) |
| `tests/test_repo_invariants.py` | Tier-3 deterministic governance guardrails |
| `alx/reviewer.py` | Kioku reviewer controls and Anki webview bridge |
| `alx/config.py`, `alx/profiles.py` | Settings persistence, installed version, profile defaults and migration |
| `alx/ui/ai_settings.py`, `alx/models.py` | Shared credentials, editable picker and cost hints |
| `alx/ui/note_fields.py`, `alx/prompts.py` | Extra input mappings and prompt rendering |
| `alx/processing.py`, `alx/providers.py` | Generation decisions, provider requests and discovery |
| `alx/ui/config_dialog.py` | Settings dialog, version display, and update channel |
| `__init__.py` | Add-ons Config action and startup |
| `alx/updates.py` | Release selection, confirmation, download checks and Anki installer handoff |
| `tools/build_addon.py` | Explicit runtime file list and reproducible archive build |
| `tests/test_build_addon.py`, `tests/test_updates.py` | Offline package and release tests |
