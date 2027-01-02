"""Note processing routines for AI Language Explainer."""

from __future__ import annotations

import os
import traceback

from .config import CONFIG
from .logging import debug_log
from .models import DEFAULT_REASONING_LEVEL
from .profiles import PROFILE_DEFAULTS
from .prompts import render_prompt
from .providers import generate_text

# process_note() uses a generate_text flag, so call the provider through this alias.
provider_generate_text = generate_text

SUPPORTED_TEXT_PROVIDERS = ("openai", "gemini", "anthropic")
_PROVIDER_LABELS = {
    "openai": "OpenAI",
    "gemini": "Gemini",
    "anthropic": "Anthropic",
}
_DEFAULT_MODELS = {p: PROFILE_DEFAULTS[f"{p}_model"] for p in SUPPORTED_TEXT_PROVIDERS}


def _backend_generate_audio(api_key, text, *, settings):
    """Import the Anki audio backend only when audio is actually generated."""
    from ..api_handler import generate_audio as backend_generate_audio

    return backend_generate_audio(api_key, text, settings=settings)


def normalized_text_provider(config=None) -> str:
    """Return the configured text provider, defaulting to legacy OpenAI."""

    settings = CONFIG if config is None else config
    provider = settings.get("text_provider") if hasattr(settings, "get") else None
    if not isinstance(provider, str) or not provider.strip():
        return "openai"
    return provider.strip().lower()


def missing_credentials_message(*, needs_text: bool, needs_audio: bool, config=None):
    """Return a safe credential error, or None when generation can proceed."""

    settings = CONFIG if config is None else config
    if needs_text:
        provider = normalized_text_provider(settings)
        if provider not in SUPPORTED_TEXT_PROVIDERS:
            return "Unsupported text provider. Choose OpenAI, Gemini, or Anthropic in settings."
        key = _config_secret(settings, f"{provider}_key")
        if not key:
            label = _PROVIDER_LABELS[provider]
            return f"No {label} API key set. Please set your API key in the settings."

    if needs_audio and settings.get("tts_engine", "OpenAI TTS") == "OpenAI TTS":
        if not _config_secret(settings, "openai_key"):
            return "No OpenAI API key set. OpenAI TTS requires an OpenAI API key."
    if needs_audio and settings.get("tts_engine") == "ElevenLabs":
        if not _config_secret(settings, "elevenlabs_key") or not settings.get("elevenlabs_voice_id"):
            return "ElevenLabs requires a shared API key and a voice ID for this profile."
    return None


def _config_secret(settings, key: str) -> str:
    value = settings.get(key, "") if hasattr(settings, "get") else ""
    return value.strip() if isinstance(value, str) else ""


def _text_request_settings(settings=None):
    config = CONFIG if settings is None else settings
    provider = normalized_text_provider(config)
    api_key = _config_secret(config, f"{provider}_key")
    model_value = config.get(f"{provider}_model", "") if hasattr(config, "get") else ""
    model = model_value.strip() if isinstance(model_value, str) else ""
    if not model:
        model = _DEFAULT_MODELS.get(provider, "")
    level_value = (
        config.get(f"{provider}_reasoning_level", DEFAULT_REASONING_LEVEL)
        if hasattr(config, "get")
        else DEFAULT_REASONING_LEVEL
    )
    if level_value is None or (isinstance(level_value, str) and not level_value.strip()):
        reasoning_level = DEFAULT_REASONING_LEVEL
    elif isinstance(level_value, str):
        reasoning_level = level_value.strip().lower()
    else:
        reasoning_level = level_value
    return provider, api_key, model, reasoning_level


def _provider_label(provider: str) -> str:
    return _PROVIDER_LABELS.get(provider, "the AI provider")


def process_note_debug(note, generate_text, generate_audio, override_text, override_audio, progress_callback=None, *, config=None):
    """
    Process a note to generate text explanations and/or audio based on user preferences.
    
    This function implements a 4-checkbox system:
    1. generate_text: Whether user wants to generate explanation text
    2. generate_audio: Whether user wants to generate explanation audio  
    3. override_text: Whether to override existing explanation text (only shown if content exists)
    4. override_audio: Whether to override existing explanation audio (only shown if content exists)
    
    Logic Flow:
    - Text is generated if: user wants it AND (field is empty OR override requested) AND feature not disabled
    - Audio is generated if: user wants it AND (field is empty OR override requested) AND feature not disabled
    - If nothing needs generation, the function exits early with appropriate reasoning
    
    Args:
        note: The Anki note to process
        generate_text: Boolean - whether to generate explanation text
        generate_audio: Boolean - whether to generate explanation audio
        override_text: Boolean - whether to override existing explanation text
        override_audio: Boolean - whether to override existing explanation audio  
        progress_callback: Optional function to call with progress updates
        
    Returns:
        tuple: (success: bool, message: str) indicating result and details
    """
    # Retain the selected fields and provider even if settings change during a request.
    settings = (CONFIG if config is None else config).copy()
    debug_log("=== PROCESS NOTE START ===")
    debug_log(f"Note ID: {note.id}")
    
    try:
        # Extract data from note
        debug_log("Extracting data from note")
        word = note[settings["word_field"]] if settings["word_field"] in note else ""
        sentence = note[settings["sentence_field"]] if settings["sentence_field"] in note else ""
        debug_log(f"Word field: {settings['word_field']} (length {len(word) if isinstance(word, str) else 0})")
        debug_log(f"Sentence field: {settings['sentence_field']} (length {len(sentence) if isinstance(sentence, str) else 0})")
        
        # Check if text generation is disabled in settings
        text_generation_disabled = settings.get("disable_text_generation", False)
        debug_log(f"Text generation disabled: {text_generation_disabled}")
        
        # === STEP 1: Check current field states ===
        # Check what content currently exists in the target fields
        explanation_exists = settings["explanation_field"] in note and bool(note[settings["explanation_field"]].strip())
        audio_exists = settings["explanation_audio_field"] in note and bool(note[settings["explanation_audio_field"]].strip())
        
        debug_log(f"=== FIELD STATE ANALYSIS ===")
        debug_log(f"Explanation field '{settings['explanation_field']}' exists: {explanation_exists}")
        debug_log(f"Audio field '{settings['explanation_audio_field']}' exists: {audio_exists}")
        
        # === STEP 2: Log user's checkbox selections ===
        debug_log(f"=== USER CHECKBOX SELECTIONS ===")
        debug_log(f"Generate Text checkbox: {generate_text}")
        debug_log(f"Generate Audio checkbox: {generate_audio}")  
        debug_log(f"Override Text checkbox: {override_text}")
        debug_log(f"Override Audio checkbox: {override_audio}")
        
        # === STEP 3: Check system settings ===
        debug_log(f"=== SYSTEM SETTINGS ===")
        debug_log(f"Text generation disabled: {text_generation_disabled}")
        debug_log(f"Audio generation disabled: {settings.get('disable_audio', False)}")
        
        # === STEP 4: Determine what should be generated ===
        # 
        # Core Logic for Generation Decision:
        # For each content type (text/audio), we generate if ALL three conditions are met:
        # 1. User wants generation (checkbox checked)
        # 2. Content is needed (field is empty OR user explicitly wants to override existing content)
        # 3. Feature is allowed (not disabled in settings)
        #
        # This ensures that:
        # - Empty fields get auto-generated when user requests generation
        # - Existing content is preserved unless user explicitly chooses to override
        # - Disabled features are respected regardless of user choices
        debug_log(f"=== GENERATION DECISION LOGIC ===")
        
        # Text decision breakdown
        text_user_wants = generate_text  # Did user check "Generate Text"?
        text_needed = not explanation_exists or override_text  # Is text needed? (empty OR override requested)
        text_allowed = not text_generation_disabled  # Is text generation enabled in settings?
        should_generate_text = text_user_wants and text_needed and text_allowed
        
        debug_log(f"TEXT DECISION:")
        debug_log(f"  User wants text generation: {text_user_wants}")
        debug_log(f"  Text needed (empty field OR override requested): {text_needed}")
        debug_log(f"    - Field is empty: {not explanation_exists}")
        debug_log(f"    - Override requested: {override_text}")
        debug_log(f"  Text generation allowed (not disabled): {text_allowed}")
        debug_log(f"  FINAL TEXT DECISION: {should_generate_text}")
        
        # Audio decision breakdown  
        audio_user_wants = generate_audio  # Did user check "Generate Audio"?
        audio_needed = not audio_exists or override_audio  # Is audio needed? (empty OR override requested)
        audio_allowed = not settings.get("disable_audio", False)  # Is audio generation enabled in settings?
        should_generate_audio = audio_user_wants and audio_needed and audio_allowed
        
        debug_log(f"AUDIO DECISION:")
        debug_log(f"  User wants audio generation: {audio_user_wants}")
        debug_log(f"  Audio needed (empty field OR override requested): {audio_needed}")
        debug_log(f"    - Field is empty: {not audio_exists}")
        debug_log(f"    - Override requested: {override_audio}")
        debug_log(f"  Audio generation allowed (not disabled): {audio_allowed}")
        debug_log(f"  FINAL AUDIO DECISION: {should_generate_audio}")
        
        # === STEP 5: Early exit check ===
        debug_log(f"=== EARLY EXIT CHECK ===")
        if not should_generate_text and not should_generate_audio:
            debug_log("EARLY EXIT: Nothing to generate")
            debug_log(f"Reason: should_generate_text={should_generate_text}, should_generate_audio={should_generate_audio}")
            
            # Provide more specific feedback about why nothing was generated
            reasons = []
            if not text_user_wants and not audio_user_wants:
                reasons.append("no generation requested")
            elif text_generation_disabled and settings.get("disable_audio", False):
                reasons.append("both text and audio generation disabled in settings")
            elif explanation_exists and not override_text and audio_exists and not override_audio:
                reasons.append("content already exists and no override requested")
            elif explanation_exists and not override_text:
                reasons.append("text content already exists and text override not requested")
            elif audio_exists and not override_audio:
                reasons.append("audio content already exists and audio override not requested")
            else:
                reasons.append("generation conditions not met")
            
            reason_text = ", ".join(reasons)
            debug_log(f"Early exit reason: {reason_text}")
            return True, f"Skipped: {reason_text}"
        
        debug_log(f"PROCEEDING: At least one type of generation is needed")
        debug_log(f"Will generate text: {should_generate_text}")
        debug_log(f"Will generate audio: {should_generate_audio}")

        # Validate destinations before any billable request. A profile may have
        # been configured for another collection with different fields.
        inputs = {settings["word_field"], settings["sentence_field"]}
        inputs.update(row.get("field") for row in settings.get("extra_fields", []) if isinstance(row, dict))
        text_target = settings["explanation_field"]
        audio_target = settings["explanation_audio_field"]
        for needed, target, label in (
            (should_generate_text, text_target, "explanation"),
            (should_generate_audio, audio_target, "audio"),
        ):
            if not needed:
                continue
            if not target or target not in note:
                return False, f"Choose an existing {label} output field in Note & Fields."
            if target in inputs or (text_allowed and audio_allowed and text_target == audio_target):
                return False, "Choose separate input and output fields in Note & Fields."

        cred_error = missing_credentials_message(
            needs_text=should_generate_text,
            needs_audio=should_generate_audio, config=settings,
        )
        if cred_error:
            debug_log("Missing credentials for requested generation")
            return False, cred_error
        
        # Generate explanation text only when needed. Prompt validation happens here.
        explanation = None
        if should_generate_text:
            debug_log("Text generation needed - preparing prompt")
            try:
                prompt = render_prompt(settings, note)
            except ValueError as e:
                debug_log(f"Prompt rendering failed: {e}")
                return False, str(e)

            provider, api_key, model, reasoning_level = _text_request_settings(settings)
            debug_log(f"Calling generate_text with provider={provider}, reasoning_level={reasoning_level}")
            try:
                if progress_callback and callable(progress_callback):
                    progress_callback(f"Sending request to {_provider_label(provider)}...")

                if reasoning_level == DEFAULT_REASONING_LEVEL:
                    explanation = provider_generate_text(provider, api_key, model, prompt)
                else:
                    explanation = provider_generate_text(
                        provider, api_key, model, prompt, reasoning_level=reasoning_level
                    )
                if not isinstance(explanation, str) or not explanation.strip():
                    debug_log("Provider returned an empty explanation")
                    return False, "The AI provider returned an empty explanation."
                debug_log(f"Received explanation length: {len(explanation)}")

                if progress_callback and callable(progress_callback):
                    progress_callback(f"Received explanation from {_provider_label(provider)}")
            except Exception as e:
                debug_log(f"Error in generate_text: {str(e)}")
                return False, str(e)
        else:
            debug_log("Text generation not needed - using existing content for audio generation")
            # Use existing explanation for audio generation if available
            if text_target != audio_target and explanation_exists:
                explanation = note[settings["explanation_field"]]
                debug_log("Using existing explanation text for audio generation")
            else:
                # Use word for audio generation if no explanation exists
                explanation = word if word else "テスト"
                debug_log("No existing explanation, using word for audio generation")
            
            if progress_callback and callable(progress_callback):
                progress_callback("Using existing content for audio generation")
        
        # Save explanation to note (only if text generation was performed and we have new content)
        if should_generate_text and settings["explanation_field"] in note:
            debug_log(f"Saving newly generated explanation to field: {settings['explanation_field']}")
            try:
                note[settings["explanation_field"]] = explanation
                debug_log("Newly generated explanation saved to note")
                
                if progress_callback and callable(progress_callback):
                    progress_callback("Explanation saved to note")
            except Exception as e:
                debug_log(f"Error setting explanation field: {settings['explanation_field']}: {str(e)}")
                return False, f"Error saving explanation to note: {str(e)}"
        elif not should_generate_text:
            debug_log("Text generation not performed, skipping explanation field update")
        
        # Audio generation using the selected TTS engine
        debug_log("Starting audio generation step")
        audio_path_result = [None]
        audio_error = None

        # Check if audio generation should be performed
        if should_generate_audio:
            debug_log("Audio generation needed - proceeding with TTS")
            # Only generate if the audio field exists
            if settings["explanation_audio_field"] in note:
                debug_log(f"Audio field found: {settings['explanation_audio_field']}")
                try:
                    # Update progress callback
                    if progress_callback and callable(progress_callback):
                        progress_callback(f"Generating audio with {settings['tts_engine']}...")
                    # Generate audio using the explanation text (existing or newly generated)
                    debug_log(f"Calling generate_audio with engine: {settings['tts_engine']}")
                    debug_log(
                        f"Audio generation parameters: api_key_set={bool(_config_secret(settings, 'openai_key'))}, "
                        f"explanation_length={len(explanation) if isinstance(explanation, str) else 0}"
                    )

                    # OpenAI TTS is the only engine that receives openai_key.
                    api_key = _config_secret(settings, "openai_key") if settings["tts_engine"] == "OpenAI TTS" else ""
                    audio_path = _backend_generate_audio(api_key, explanation, settings=settings)
                    if audio_path:
                        debug_log("Audio generated successfully")
                        audio_path_result[0] = audio_path
                    else:
                        audio_error = f"{settings['tts_engine']} audio generation failed: No audio file returned"
                        debug_log(audio_error)
                except Exception as e:
                    audio_error = f"{settings['tts_engine']} audio generation error: {str(e)}"
                    debug_log(f"Error during audio generation: {str(e)}")

                # Save audio result to note if generation was successful
                if audio_path_result[0]:
                    # If the returned value is already an Anki sound tag, use it as-is,
                    # otherwise wrap the filename in one. This prevents double "[sound:" tags
                    if str(audio_path_result[0]).startswith("[sound:") and str(audio_path_result[0]).endswith("]"):
                        note[settings["explanation_audio_field"]] = audio_path_result[0]
                    else:
                        audio_filename = os.path.basename(audio_path_result[0])
                        note[settings["explanation_audio_field"]] = f"[sound:{audio_filename}]"
                    debug_log("Audio reference saved to note")
                elif not audio_exists:
                    # Preserve existing audio if a replacement fails.
                    note[settings["explanation_audio_field"]] = "[Audio generation failed]"
                    debug_log("Audio generation failed, placeholder saved")
            else:
                audio_error = f"Audio field '{settings['explanation_audio_field']}' not found in note"
                debug_log(audio_error)
        
        elif settings.get("disable_audio", False):
            debug_log("Audio generation is disabled in settings - leaving audio field unchanged")
            # Don't modify the audio field when audio generation is disabled
        else:
            debug_log("Audio generation not needed - leaving audio field unchanged")
            # Don't modify the audio field when audio override is not requested
        
        # Save changes - wrap in try/except to catch any issues
        try:
            debug_log("Calling note.flush() to save changes")

            if progress_callback and callable(progress_callback):
                progress_callback("Saving changes to note...")

            note.flush()
            debug_log("Note.flush() completed successfully")

            if progress_callback and callable(progress_callback):
                progress_callback("Changes saved successfully")
        except Exception as e:
            debug_log(f"Error in note.flush(): {str(e)}")
            return False, f"Error saving changes to note: {str(e)}"

        # Check if audio generation failed when it was requested
        if audio_error:
            debug_log(f"=== PROCESS NOTE COMPLETED WITH AUDIO ERROR ===")
            return False, audio_error

        debug_log("=== PROCESS NOTE COMPLETED SUCCESSFULLY ===")
        return True, "Process completed successfully"
    except Exception as e:
        debug_log(f"Unexpected error in process_note: {str(e)}")
        debug_log(f"Stack trace: {traceback.format_exc()}")
        return False, f"Unexpected error: {str(e)}"

# Replace the original process_note function with the debug version
process_note = process_note_debug


__all__ = [
    "missing_credentials_message",
    "normalized_text_provider",
    "process_note",
    "process_note_debug",
]
