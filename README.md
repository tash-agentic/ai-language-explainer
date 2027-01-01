# AI Language Explainer (tash)

> **Generate AI-powered explanations for language learning with high-quality text-to-speech audio**

**Version** `2.2.0-beta.2`

**Package** `tash_ai_language_explainer`

This Anki add-on helps language learners understand vocabulary words in context by generating explanations of target words using OpenAI's models and matching audio.

This repository is an independent fork maintained at [tash-agentic/ai-language-explainer](https://github.com/tash-agentic/ai-language-explainer). Use this repository for builds, documentation and contributions.

## Origin and credit

AI Language Explainer began as [Immersion-Dojo/ai-language-explainer](https://github.com/Immersion-Dojo/ai-language-explainer), the original AnkiWeb add-on `375742312`. That project created the core explanation, prompt, and TTS workflow this fork still uses.

This fork is maintained separately. Support, releases, and install files for **AI Language Explainer (tash)** come from this repository.

## Features

### Intelligent explanations
- Automatically generates contextual explanations for target words based on an example sentence and usage.
- Choose any OpenAI text model (for example GPT-4.1, GPT-4o, or GPT-3.5) for accurate, beginner-friendly explanations.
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
- Update channel for Stable releases, with an explicit Beta opt-in for testing

### Kioku reviewer control
During review, after the answer is shown, the add-on places a compact collapsible control above the answer buttons.

- The default state is a small **✦ AI explanation ▾** toggle, sized for Kioku's mobile reviewer.
- Tap the toggle to expand **Generate explanation** and a collapse chevron.
- The control sits in the reviewer layout above Again / Hard / Good / Easy, so those buttons stay visible.
- On layouts that do not use Kioku's reviewer structure, the add-on falls back to the nearest answer-button area.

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
5. Set up your note type and field mappings.
6. Add your OpenAI API key under the **Text Generation** tab.
7. Choose a TTS engine if you want audio.
8. Leave **UI Preferences > Update channel** on **Stable (recommended)** unless you are testing. Click **Save**.

If you currently use the original add-on `375742312`, follow the one-time migration below before installing this package.

## One-time migration from add-on 375742312

**To keep your settings**, start with only the old copy installed. Anki uses the folder name to identify an add-on.

1. In **Tools > Add-ons**, select the old **AI Language Explainer** and click **View Files**. Go up one level to find the `375742312` folder.
2. Quit Anki completely. Make a private backup of that folder **outside** the add-ons directory. Its settings and logs may contain API keys.
3. Rename `375742312` to `tash_ai_language_explainer`. If that destination already exists, leave both folders alone and use the fallback below.
4. Start Anki, use **Tools > Add-ons > Install from file** to install the beta, then restart Anki. Enable the fork if the old copy was disabled.
5. Check **Tools > AI Language Explainer (tash) > Settings** for your fields and model preferences.

**For a clean install or if both copies exist**, privately save any settings you need from the old copy. Remove only the original numeric add-on in **Tools > Add-ons** and restart Anki. Install the fork if needed and re-enter any missing settings. Installing under a new name alone does not copy settings. Leaving the numeric folder in place can keep AnkiWeb prompts active even if that add-on is disabled.

## Updates from this fork

On profile open the add-on checks the fork's public GitHub releases in the background, waiting 24 hours after a successful check. The request sends no card data or API keys.

The saved **Update channel** chooses which newer releases are offered. **Stable (recommended)** is the default whenever the preference is missing or invalid, including upgrades. Stable follows newer stable releases. **Beta** is an explicit opt-in for development and testing, and it may be unstable. Beta follows newer beta and stable releases. Updates move only to a newer version.

To change the channel, open Settings, go to **UI Preferences**, choose **Update channel**, and click **Save**. Everyday review should stay on Stable.

Anki asks before downloading. Declining skips repeat reminders for that version. **Tools > AI Language Explainer (tash) > Check for updates…** retries immediately. After checking the download against GitHub's SHA-256 digest and verifying the package identity, the add-on uses Anki's installer. Restart Anki to load the update. You can also install a newer file directly.

If you installed `2.2.0-beta.1`, that build can receive `2.2.0-beta.2` through its existing update check. After updating and restarting, open Settings and opt into **Beta** if you want later beta builds. Consent is still required before any download.

## Quick setup

### 1. Basic configuration
- **Note type:** select your card type (for example "Sentence Mining" or "Vocabulary")
- **Input fields:** map your target word and sentence fields
- **Output fields:** set where explanations and audio should be saved
- **OpenAI API key:** enter your API key for text generation

Keep API keys in the add-on settings on your own machine. Do not paste keys into issues, chat, screenshots, or shared log files.

### 2. Audio setup (optional)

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
3. Enter those credentials in the TTS settings

#### OpenAI TTS (premium)
1. Use the same OpenAI API key as text generation
2. Choose from available voices (alloy, echo, fable, and others)
3. Adjust the speed between 0.5x and 3x in 0.1x intervals

## Usage

### During review
1. Review the card as usual and show the answer.
2. Tap **✦ AI explanation ▾** to expand the control, then tap **Generate explanation**.
3. Wait for text generation and audio synthesis to finish.
4. New content appears on the card.

Use the chevron to collapse the control again. You can hide the reviewer control entirely in **UI Preferences**.

### Batch processing
1. Open the Anki browser.
2. Select the cards you want to process.
3. Go to **Edit > Batch Generate AI Explanations**.
4. Monitor progress and review the results.

## Requirements

- **Anki Desktop** with Python add-on support. The beta targets modern Anki (25 and later).
- **OpenAI API key:** with sufficient credits
- **Internet connection:** for API calls
- **TTS engine (optional):** one of the supported engines for audio generation
- **Kioku (optional):** the compact reviewer control is designed to sit cleanly above Kioku's answer buttons

## Building a release package

Run this from the repository root with Python 3.12 or later.

```powershell
python tools/build_addon.py
```

This version produces `dist/ai-language-explainer-2.2.0-beta.2.ankiaddon`. The build includes only the runtime files listed in the builder.

### Delivering a beta update

1. Pick a version higher than the [published releases](https://github.com/tash-agentic/ai-language-explainer/releases). Set both `version` and `human_version` in `manifest.json` to the same `X.Y.Z-beta.N` and refresh `mod` with the Unix timestamp. Keep the package ID unchanged.
2. Test, commit, push and review the exact change. A local package alone is invisible to **Check for updates**.
3. From that clean checkout, run `python -m tools.release_beta --publish` with GitHub CLI authenticated. It builds the package, creates a GitHub prerelease at the pushed commit if missing, and verifies the public Beta download. Share the resulting release link.
4. To repeat just the public check, run `python -m tools.release_beta`. The check allows time for GitHub's feed cache, verifies the digest and package contents, and checks that Stable excludes the beta. If the published files differ, choose a new version. Never replace a published package.

As a fallback, GitHub Actions runs the same publisher after tests pass on a new beta version pushed to `main`. Pull requests only check the version. Existing prereleases are verified without uploading again. For a local-only experiment, keep the beta version bump out of `main`. Stable releases require a separate deliberate publication with the matching version tag and unchanged package filename.

### Local checks

```powershell
python tests/test_repo_invariants.py; python -m unittest discover -s tests
```

## Troubleshooting

### Common issues

**My cards keep failing to generate. Why?**

- Your OpenAI API key has expired.
- You ran out of OpenAI API credits.
- Your prompt is misconfigured. `{sentence}` and `{word}` must both be lowercase. The placeholders are case sensitive. There should be no other `{x}` placeholders in the prompt.

**The audio did not generate. Why?**

If you are using VoiceVox or AivisSpeech, keep that engine running in the background.

If you are using ElevenLabs or OpenAI TTS, check that you have an internet connection.

**Why do cards fail to generate in bulk after a few cards?**

New OpenAI developer accounts often have a low rate limit for the first few days. Wait a few days and generate a few cards at a time.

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
