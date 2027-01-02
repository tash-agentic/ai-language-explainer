# AI Language Explainer (tash)

> **Generate AI-powered explanations for language learning with high-quality text-to-speech audio**

**Source build** `2.2.0-nightly.3`

**Package** `tash_ai_language_explainer`

This Anki add-on helps language learners understand vocabulary words in context by generating explanations of target words using OpenAI, Google Gemini or Anthropic Claude, with optional matching audio.

This repository is an independent fork maintained at [tash-agentic/ai-language-explainer](https://github.com/tash-agentic/ai-language-explainer). Use this repository for builds, documentation and contributions.

## Origin and credit

AI Language Explainer began as [Immersion-Dojo/ai-language-explainer](https://github.com/Immersion-Dojo/ai-language-explainer), the original AnkiWeb add-on `375742312`. That project created the core explanation, prompt, and TTS workflow this fork still uses.

This fork is maintained separately. Support, releases, and install files for **AI Language Explainer (tash)** come from this repository.

## Features

### Intelligent explanations
- Automatically generates contextual explanations for target words based on an example sentence and usage.
- Pick a suggested model, fetch models from your provider or enter a model ID directly, and configure model-accurate reasoning levels.
- Customizable prompts to match your learning style and level.

### High-quality audio generation
- **Multiple TTS engines:** VoiceVox, AivisSpeech, ElevenLabs, or OpenAI TTS
- **Voice preview and selection:** listen to samples and choose a preferred voice for AivisSpeech and VoiceVox
- **Adjustable speed:** change OpenAI TTS speed with a slider
- **Batch processing:** generate audio for multiple cards at once

### Flexible configuration
- Works with any note type, with configurable fields
- Tabbed settings that show the installed version
- Options to disable text generation, disable audio generation, or hide the reviewer control
- Update channel for Stable releases, with an explicit Nightly opt-in for testing

### Kioku reviewer control
After showing the answer, tap **Generate explanation** once to fill missing enabled outputs. The compact button stays above the answer buttons at a fixed size. When every enabled output already has content, you can choose what to replace or cancel. Use the browser for selective replacements across several cards.

### User experience
- Generation during card review
- Batch processing from the browser
- Error handling and local logs

## Installation

This fork is installed from a release file. It is a separate add-on from the original numeric AnkiWeb package `375742312`.

1. Use the supplied `.ankiaddon` file, build one below, or download a published build from [this fork's releases](https://github.com/tash-agentic/ai-language-explainer/releases).
2. In Anki, open **Tools > Add-ons > Install from file** and choose that `.ankiaddon` file.
3. Restart Anki.
4. Open Settings from **Tools > AI Language Explainer (tash) > Settings** or **Tools > Add-ons > AI Language Explainer (tash) > Config**. The installed version is shown at the top of Settings.
5. On **Note & Fields**, choose your note type, word and sentence. Choose separate output fields for explanation and audio, or disable the corresponding generation option.
6. Open **AI Preferences**. Your existing OpenAI key will already be there, masked. Add keys for any other services you plan to use.
7. Choose a provider, model and prompt under **Text Generation**. Choose a speech engine under **TTS Generation** or disable audio.
8. Leave **General > Update channel** on **Stable (recommended)** unless you are testing. Click **Save**.

If you currently use the original add-on `375742312`, follow the one-time migration below before installing this package.

## One-time migration from add-on 375742312

**To keep your settings**, start with only the old copy installed. Anki uses the folder name to identify an add-on.

1. In **Tools > Add-ons**, select the old **AI Language Explainer** and click **View Files**. Go up one level to find the `375742312` folder.
2. Quit Anki completely. Make a private backup of that folder **outside** the add-ons directory. Its settings and logs may contain API keys.
3. Rename `375742312` to `tash_ai_language_explainer`. If that destination already exists, leave both folders alone and use the fallback below.
4. Start Anki, use **Tools > Add-ons > Install from file** to install the nightly build, then restart Anki. Enable the fork if the old copy was disabled.
5. Check **Tools > AI Language Explainer (tash) > Settings** for your fields and model preferences.

**For a clean install or if both copies exist**, privately save any settings you need from the old copy. Remove only the original numeric add-on in **Tools > Add-ons** and restart Anki. Install the fork if needed and re-enter any missing settings. Installing under a new name alone does not copy settings. Leaving the numeric folder in place can keep AnkiWeb prompts active even if that add-on is disabled.

## Updates from this fork

On profile open the add-on checks the fork's public GitHub releases in the background, waiting 24 hours after a successful check. The request sends no card data or API keys.

The saved **Update channel** chooses which newer releases are offered. **Stable (recommended)** is the default whenever the preference is missing or invalid, including upgrades. Stable follows newer stable releases. **Nightly** is an explicit opt-in for development and testing, and it may be unstable. Nightly follows newer nightly and stable releases. Updates move only to a newer version.

To change the channel, open Settings, go to **General**, choose **Update channel**, and click **Save**. Everyday review should stay on Stable.

Anki asks before downloading. Declining skips repeat reminders for that version. Choose **Check for updates…** on **General** or in the Tools submenu to retry immediately. Both use the saved channel. After checking the download against GitHub's SHA-256 digest and verifying the package identity, the add-on uses Anki's installer. Restart Anki to load the update. You can also install a newer file directly.

If you are upgrading from an older `-beta.N` build, install a `2.2.0-nightly.1` (or newer) `.ankiaddon` file once via **Tools > Add-ons > Install from file** and restart Anki. Any saved Beta channel preference migrates to **Nightly** automatically, and future nightly updates will arrive through **Check for updates**. Consent is still required before any download.

## Quick setup

### Profiles and prompts

**General** opens first. When upgrading, your existing setup becomes **Default**. Use **Duplicate** to try a different prompt on the same note type or **New** for a fresh profile. Each profile remembers the note type, mappings, provider, models, reasoning levels, prompt, speech options and reviewer visibility. You can rename profiles or delete all but the last one. Switch freely while editing. **Save** commits all profile edits and activates the selected one. **Cancel** discards the edits.

**Export…** saves the active profile (note mappings, extra inputs, provider, models, reasoning levels, prompt, speech settings, and reviewer visibility) to a portable `.alx-profile.json` file without API keys or app-wide settings. **Import…** loads a profile file, lets you import as a new profile or replace an existing one with the same name, leaves API keys untouched, and only commits when you click **Save** (**Cancel** discards it).

Under **Note & Fields**, click **Add field** for each additional input. For example, map `context` to a field called *Usage Notes* and use `Explain {word} as used in {sentence}. Consider {context}.` Placeholder names are case-sensitive. Use double braces for literal braces. In **Text Generation**, place the cursor in the prompt and use **Insert field…** to add a placeholder. Only mapped output fields are written.

### Providers, privacy and cost

**AI Preferences** holds shared keys for OpenAI, Gemini, Claude and ElevenLabs. Changing profiles leaves them alone. Anki stores these keys locally in the add-on configuration. Keep that file and logs private. Generating text sends the rendered prompt with its substituted note content to the selected provider. Cloud speech services receive the text to speak.

On narrow screens the tabs read **General**, **Fields**, **AI**, **Text** and **Audio**. Scroll each page vertically. **Save** and **Cancel** remain in reach.

**Only show recommended models** starts enabled in **AI Preferences**. The **Recommended only** checkbox in **Text Generation** controls the same setting across profiles. These suggestions focus on brief explanations in the target language, contextual meaning and natural speech. Turn the filter off to see older models, variants and newly fetched IDs. Existing model IDs stay active even if filtered out. New profiles start with GPT-6 Luna for OpenAI.

**Text Generation** includes offline suggestions and a model-aware **Reasoning level** selector that displays the exact levels supported by recognized models (or **Not supported** for non-reasoning models), and falls back to all reasoning levels for that provider when you enter an unrecognized custom model ID (choose **Model default** if a provider rejects a level). **Fetch models** requests a list with the corresponding key. You can type an exact ID even if it is missing from the list. The separate **Hide higher-cost models** option starts enabled and filters suggestions by model family. Disable it to see higher-cost recommendations. A saved or typed model can still run and incur charges. This is a hint, not a spending limit. Confirm availability and pricing for your account before batch generation.

See the model catalogs for [OpenAI](https://developers.openai.com/api/docs/models), [Gemini](https://ai.google.dev/gemini-api/docs/models) and [Claude](https://platform.claude.com/docs/en/models/overview). Use a text model compatible with OpenAI Responses or Chat Completions, Gemini generateContent, or Anthropic Messages.

### Audio setup (optional)

#### VoiceVox (free, Japanese-focused)
1. Download and install [VOICEVOX](https://voicevox.hiroshiba.jp/)
2. Start VOICEVOX before using the add-on (runs on `http://localhost:50021`)
3. Test the connection and select a preferred voice in settings

#### AivisSpeech (free, Japanese-focused)
1. Download and install [AivisSpeech Engine](https://aivis.dev/)
2. Start the engine (runs on `http://127.0.0.1:10101`)
3. Load voices and select a default in the add-on settings
4. Download additional voices from [AivisHub](https://aivis.dev/hub)

#### ElevenLabs (premium, multilingual)
1. Create an account at [ElevenLabs](https://elevenlabs.io/)
2. Get your API key and voice ID
3. Enter the key in **AI Preferences** and the voice ID in **TTS Generation**

#### OpenAI TTS (premium)
1. Enter your OpenAI key in **AI Preferences** even if another provider generates your text
2. Choose from available voices (alloy, echo, fable, and others)
3. Adjust the speed between 0.5x and 3x in 0.1x intervals

## Usage

### During review
Show the answer on a matching note type. Tap **Generate explanation** to start generation. If you want only text or only audio, disable the other option in that profile before reviewing. To hide the control, open **General > UI Preferences**.

### Batch processing
1. Open the Anki browser.
2. Select the cards you want to process.
3. Go to **Edit > Batch Generate AI Explanations**.
4. Monitor progress and review the results.

## Requirements

- **Anki Desktop** with Python add-on support. Nightly builds target modern Anki (25 and later).
- A key with access to your chosen text provider or cloud speech service. Local speech alone requires no cloud key.
- **Internet connection:** for API calls
- **TTS engine (optional):** one of the supported engines for audio generation
- **Kioku (optional):** the compact reviewer control is designed to sit cleanly above Kioku's answer buttons

## Building a release package

Run this from the repository root with Python 3.12 or later.

```powershell
python tools/build_addon.py
```

This version produces `dist/ai-language-explainer-2.2.0-nightly.3.ankiaddon`. The build includes only the runtime files listed in the builder.

### Delivering a nightly update

1. Pick a version higher than the [published releases](https://github.com/tash-agentic/ai-language-explainer/releases). Set both `version` and `human_version` in `manifest.json` to the same `X.Y.Z-nightly.N` and refresh `mod` with the Unix timestamp. Keep the package ID unchanged.
2. Test, commit, push and review the exact change. A local package alone is invisible to **Check for updates**.
3. From that clean checkout, run `python -m tools.release_nightly --publish` with GitHub CLI authenticated. It builds the package, creates a GitHub prerelease at the pushed commit if missing, and verifies the public Nightly download. Share the resulting release link.
4. To repeat just the public check, run `python -m tools.release_nightly`. The check allows time for GitHub's feed cache, verifies the digest and package contents, and checks that Stable excludes the nightly. If the published files differ, choose a new version. Never replace a published package.

As a fallback, GitHub Actions runs the same publisher after tests pass on a new nightly version pushed to `main`. Pull requests only check the version. Existing prereleases are verified without uploading again. For a local-only experiment, keep the nightly version bump out of `main`. Stable releases require a separate deliberate publication with the matching version tag and unchanged package filename.

### Local checks

```powershell
python tests/test_repo_invariants.py; python -m unittest discover -s tests
```

## Troubleshooting

### Common issues

**My cards keep failing to generate. Why?**

- Check the active profile, field mappings and model ID. Select distinct input and output fields.
- Check the selected provider's key, permissions, billing and rate limits.
- Match each prompt placeholder to a configured input. Use `{word}` and `{sentence}` in lowercase.

**The audio did not generate. Why?**

If you are using VoiceVox or AivisSpeech, keep that engine running in the background.

If you are using ElevenLabs or OpenAI TTS, check that you have an internet connection.

**Why do cards fail to generate in bulk after a few cards?**

Check your provider's rate limits and remaining credits, then try a smaller batch.

**Anki still asks about the original add-on after I switched.**

Follow the one-time migration above, then restart Anki. Disabling the original add-on can leave those AnkiWeb prompts in place.

### Debug information

See [DEBUG_INSTRUCTIONS.md](DEBUG_INSTRUCTIONS.md) before collecting logs. Review log files locally and remove API keys, tokens, and other secrets before sharing anything.

The add-on directory can contain the following files.
- `debug_log.txt` — general operation logs
- `crash_log.txt` — system information written when Anki shuts down
- `process_debug.txt` — extra processing details, when present

## Contributing

Send changes to [this fork](https://github.com/tash-agentic/ai-language-explainer/pulls). When discussing a bug, include the add-on version, Anki version, operating system, and steps to reproduce it. Redact secrets first.
