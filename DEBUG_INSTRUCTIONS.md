# Debugging Instructions for AI Language Explainer (tash)

These steps collect debugging information for **AI Language Explainer (tash)**, package `tash_ai_language_explainer`, version `2.2.0-beta.2`.

Use the [fork repository](https://github.com/tash-agentic/ai-language-explainer) to identify the build you are testing.

## Keep secrets private

Add-on logs and settings can contain API keys, tokens, prompts, and card text. The debug log may include the loaded configuration.

Review the following before sharing anything.
- Do **not** send API keys, tokens, passwords, or other credentials.
- Do **not** attach `meta.json`, exported settings, or screenshots of the settings dialog if they show secrets.
- Open each log file and remove keys, tokens, and any private card content.
- Share only the redacted log excerpts needed to diagnose the problem.

If a key was exposed, revoke it in the provider's dashboard and create a new one.

## 1. Reproduce the problem

Try either of these steps.
- Selecting a card in the browser and generating an explanation, or
- Showing a card answer during review, expanding **✦ AI explanation ▾**, and tapping **Generate explanation**

## 2. Collect debug logs

After the failure, these files may be present in the add-on directory.

- `debug_log.txt` — detailed operation logs, which can include configuration values
- `crash_log.txt` — system information written when Anki shuts down
- `process_debug.txt` — extra processing details, when present

## 3. Find the add-on directory

1. Open Anki.
2. Go to **Tools > Add-ons**.
3. Select **AI Language Explainer (tash)** or `tash_ai_language_explainer`.
4. Click **View Files**.

This opens the add-on directory where the log files are stored.

If you still have the original numeric add-on installed, do **not** collect logs from `375742312` for this fork. Finish the one-time migration in [README.md](README.md), then reproduce the problem on **AI Language Explainer (tash)**.

## 4. Share redacted debug information

1. Copy the relevant log files.
2. Redact secrets and private card text as described above.
3. Include the following details with the redacted excerpts.
   - A description of what you were doing when the problem occurred
   - The add-on version (`2.2.0-beta.2`, the version shown at the top of Settings, or the version shown in **Tools > Add-ons**)
   - Your Anki version
   - Your operating system version
   - Any error messages you saw

## Additional debugging steps

If Anki closes immediately and you cannot open the log files, run Anki from a terminal to capture the error output. Copy the messages, then redact any secrets before sharing them.

### On macOS
1. Open Terminal.
2. Run `/Applications/Anki.app/Contents/MacOS/Anki`
3. Try to reproduce the problem.
4. Copy any error messages that appear in the terminal.

### On Windows
1. Open Command Prompt.
2. Change to your Anki installation directory.
3. Run `anki.exe`
4. Try to reproduce the problem.
5. Copy any error messages that appear in the command prompt.

### On Linux
1. Open Terminal.
2. Run `anki`
3. Try to reproduce the problem.
4. Copy any error messages that appear in the terminal.
