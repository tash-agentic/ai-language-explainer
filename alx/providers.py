"""Standalone text adapters for OpenAI, Anthropic Claude, and Gemini.

Uses only the Python standard library so CI and Anki can call the adapters
without extra packages. HTTP targets stay on the official provider hosts.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .models import (
    DEFAULT_REASONING_LEVEL,
    VALID_REASONING_LEVELS,
    ReasoningSpec,
    normalize_reasoning_level,
    reasoning_spec,
)

PROVIDERS = ("openai", "anthropic", "gemini")
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_LIST_PAGES = 50
ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_MAX_TOKENS = 4096
DEFAULT_MAX_OUTPUT_TOKENS = 4096
_OPENAI_MAX_OUTPUT_TOKENS = {
    "none": 4096,
    "minimal": 8192,
    "low": 8192,
    "medium": 16384,
    "high": 32768,
    "xhigh": 32768,
    "max": 32768,
}
# Cap synchronous Anthropic max_tokens at 16,384 to bound cost and latency within
# our 60s stdlib urllib timeout for concise explanations (and stay below the ~21k
# non-streaming threshold used by Anthropic SDKs).
_ANTHROPIC_ADAPTIVE_MAX_TOKENS = {
    "off": 4096,
    "low": 8192,
    "medium": 12288,
    "high": 16384,
    "xhigh": 16384,
    "max": 16384,
}
_GEMINI_LEVEL_MAX_OUTPUT_TOKENS = {
    "minimal": 8192,
    "low": 8192,
    "medium": 16384,
    "high": 32768,
    "xhigh": 32768,
}
USER_AGENT = "ai-language-explainer"

OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODELS_URL = "https://api.openai.com/v1/models"
ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_MODELS_URL = "https://api.anthropic.com/v1/models"
GEMINI_API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_MODELS_URL = f"{GEMINI_API_ROOT}/models"

_TRUSTED_HOSTS = frozenset({
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
})
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_OPENAI_SKIP = (
    "embedding",
    "moderation",
    "whisper",
    "tts",
    "dall-e",
    "dalle",
    "transcribe",
    "realtime",
    "sora",
    "davinci",
    "babbage",
    "audio",
    "image",
    "instruct",
)
_GEMINI_SKIP = (
    "embed",
    "imagen",
    "veo",
    "tts",
    "image",
    "aqa",
)
_GEMINI_BLOCKED_FINISH = frozenset({
    "SAFETY",
    "RECITATION",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
    "LANGUAGE",
    "ESCALATION",
})
_GEMINI_BLOCK_REASONS = frozenset({
    "SAFETY",
    "OTHER",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "IMAGE_SAFETY",
})


class _HttpStatus(Exception):
    """Internal HTTP failure that keeps the parsed body off public errors."""

    def __init__(self, status: int, payload: Any):
        super().__init__(status)
        self.status = status
        self.payload = payload


class _RejectRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so Authorization and API-key headers never hop hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_RejectRedirects)


def generate_text(
    provider: str,
    api_key: str,
    model: str,
    prompt: str,
    reasoning_level: str | None = None,
) -> str:
    """Return model text for one prompt. Raises ValueError or RuntimeError."""

    provider_id = _require_provider(provider)
    key = _require_secret(api_key)
    model_id = _require_model(provider_id, model)
    text = _require_prompt(prompt)
    level, spec = _require_reasoning(provider_id, model_id, reasoning_level)
    if provider_id == "openai":
        return _generate_openai(key, model_id, text, level)
    if provider_id == "anthropic":
        return _generate_anthropic(key, model_id, text, level, spec)
    return _generate_gemini(key, model_id, text, level, spec)


def list_models(provider: str, api_key: str) -> list[str]:
    """Return current text-model IDs from the provider's official list API."""

    provider_id = _require_provider(provider)
    key = _require_secret(api_key)
    if provider_id == "openai":
        return _list_openai_models(key)
    if provider_id == "anthropic":
        return _list_anthropic_models(key)
    return _list_gemini_models(key)


def _require_provider(provider: Any) -> str:
    if not isinstance(provider, str) or not provider.strip():
        raise ValueError("Missing provider")
    provider_id = provider.strip().lower()
    if provider_id not in PROVIDERS:
        raise ValueError("Unsupported provider")
    return provider_id


def _require_secret(api_key: Any) -> str:
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Missing API key")
    key = api_key.strip()
    if not key.isascii() or not key.isprintable():
        raise ValueError("Invalid API key")
    return key


def _require_prompt(prompt: Any) -> str:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Missing prompt")
    return prompt


def _require_model(provider: str, model: Any) -> str:
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Missing model")
    model_id = model.strip()
    if provider == "gemini" and model_id.startswith("models/"):
        model_id = model_id[len("models/"):]
    if not _MODEL_ID.fullmatch(model_id):
        raise ValueError("Invalid model")
    return model_id


def _require_reasoning(provider: str, model: str, reasoning_level: Any) -> tuple[str, ReasoningSpec]:
    spec = reasoning_spec(provider, model)
    if reasoning_level is None:
        return DEFAULT_REASONING_LEVEL, spec
    if not isinstance(reasoning_level, str):
        raise ValueError("Unsupported reasoning level")
    level = normalize_reasoning_level(reasoning_level)
    if level == DEFAULT_REASONING_LEVEL:
        return level, spec
    if level not in VALID_REASONING_LEVELS:
        raise ValueError("Unsupported reasoning level")
    if not spec.accepts(level):
        raise ValueError(f"Reasoning level '{level}' is not supported for {model}")
    return level, spec


def _generate_openai(
    api_key: str,
    model: str,
    prompt: str,
    reasoning_level: str = DEFAULT_REASONING_LEVEL,
) -> str:
    headers = _openai_headers(api_key)
    if _openai_prefers_chat(model):
        try:
            payload = _http(
                "POST",
                OPENAI_CHAT_URL,
                headers,
                _openai_chat_body(model, prompt, reasoning_level),
            )
            return _openai_chat_text(payload)
        except _HttpStatus as err:
            if _should_retry_openai_responses(err):
                payload = _openai_http(
                    OPENAI_RESPONSES_URL,
                    headers,
                    _openai_responses_body(model, prompt, reasoning_level),
                )
                return _openai_responses_text(payload)
            raise _public_http_error("OpenAI", err) from None
    try:
        payload = _http(
            "POST",
            OPENAI_RESPONSES_URL,
            headers,
            _openai_responses_body(model, prompt, reasoning_level),
        )
        return _openai_responses_text(payload)
    except _HttpStatus as err:
        if _should_retry_openai_chat(err):
            payload = _openai_http(
                OPENAI_CHAT_URL,
                headers,
                _openai_chat_body(model, prompt, reasoning_level),
            )
            return _openai_chat_text(payload)
        raise _public_http_error("OpenAI", err) from None


def _generate_anthropic(
    api_key: str,
    model: str,
    prompt: str,
    reasoning_level: str = DEFAULT_REASONING_LEVEL,
    spec: ReasoningSpec | None = None,
) -> str:
    active_spec = spec if spec is not None else reasoning_spec("anthropic", model)
    payload = _post_json(
        ANTHROPIC_MESSAGES_URL,
        _anthropic_headers(api_key),
        _anthropic_body(model, prompt, reasoning_level, active_spec),
        "Anthropic",
    )
    return _anthropic_text(payload)


def _generate_gemini(
    api_key: str,
    model: str,
    prompt: str,
    reasoning_level: str = DEFAULT_REASONING_LEVEL,
    spec: ReasoningSpec | None = None,
) -> str:
    active_spec = spec if spec is not None else reasoning_spec("gemini", model)
    quoted = urllib.parse.quote(model, safe=".-_:")
    url = f"{GEMINI_MODELS_URL}/{quoted}:generateContent"
    payload = _post_json(
        url,
        _gemini_headers(api_key),
        _gemini_body(prompt, reasoning_level, active_spec),
        "Gemini",
    )
    return _gemini_text(payload)


def _list_openai_models(api_key: str) -> list[str]:
    headers = _openai_headers(api_key)
    collected: list[str] = []
    seen: set[str] = set()
    after = None
    for _ in range(MAX_LIST_PAGES):
        url = _with_query(OPENAI_MODELS_URL, {"after": after}) if after else OPENAI_MODELS_URL
        payload = _get_json(url, headers, "OpenAI")
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise RuntimeError("OpenAI returned an invalid model list")
        for row in rows:
            model_id = row.get("id") if isinstance(row, dict) else None
            if isinstance(model_id, str) and _openai_is_text_model(model_id) and model_id not in seen:
                seen.add(model_id)
                collected.append(model_id)
        if not payload.get("has_more"):
            return collected
        after = payload.get("last_id")
        if not isinstance(after, str) or not after:
            raise RuntimeError("OpenAI model list pagination failed")
    raise RuntimeError("OpenAI model list pagination failed")


def _list_anthropic_models(api_key: str) -> list[str]:
    headers = _anthropic_headers(api_key)
    collected: list[str] = []
    seen: set[str] = set()
    after_id = None
    for _ in range(MAX_LIST_PAGES):
        query = {"limit": "1000"}
        if after_id:
            query["after_id"] = after_id
        payload = _get_json(_with_query(ANTHROPIC_MODELS_URL, query), headers, "Anthropic")
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise RuntimeError("Anthropic returned an invalid model list")
        for row in rows:
            if not isinstance(row, dict):
                continue
            model_id = row.get("id")
            if (
                isinstance(model_id, str)
                and _MODEL_ID.fullmatch(model_id)
                and row.get("lifecycle") != "retired"
                and model_id not in seen
            ):
                seen.add(model_id)
                collected.append(model_id)
        if not payload.get("has_more"):
            return collected
        after_id = payload.get("last_id")
        if not isinstance(after_id, str) or not after_id:
            raise RuntimeError("Anthropic model list pagination failed")
    raise RuntimeError("Anthropic model list pagination failed")


def _list_gemini_models(api_key: str) -> list[str]:
    headers = _gemini_headers(api_key)
    collected: list[str] = []
    seen: set[str] = set()
    page_token = None
    for _ in range(MAX_LIST_PAGES):
        query = {"pageSize": "1000"}
        if page_token:
            query["pageToken"] = page_token
        payload = _get_json(_with_query(GEMINI_MODELS_URL, query), headers, "Gemini")
        rows = payload.get("models") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise RuntimeError("Gemini returned an invalid model list")
        for row in rows:
            model_id = _gemini_text_model_id(row)
            if model_id and model_id not in seen:
                seen.add(model_id)
                collected.append(model_id)
        page_token = payload.get("nextPageToken")
        if not page_token:
            return collected
        if not isinstance(page_token, str):
            raise RuntimeError("Gemini model list pagination failed")
    raise RuntimeError("Gemini model list pagination failed")


def _openai_headers(api_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }


def _anthropic_headers(api_key: str) -> dict[str, str]:
    return {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }


def _gemini_headers(api_key: str) -> dict[str, str]:
    return {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }


def _openai_responses_body(
    model: str,
    prompt: str,
    reasoning_level: str = DEFAULT_REASONING_LEVEL,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "input": prompt,
        "store": False,
        "max_output_tokens": DEFAULT_MAX_OUTPUT_TOKENS,
    }
    if reasoning_level != DEFAULT_REASONING_LEVEL:
        body["reasoning"] = {"effort": reasoning_level}
        body["max_output_tokens"] = _OPENAI_MAX_OUTPUT_TOKENS.get(reasoning_level, 16384)
    return body


def _openai_chat_body(
    model: str,
    prompt: str,
    reasoning_level: str = DEFAULT_REASONING_LEVEL,
) -> dict[str, Any]:
    body: dict[str, Any] = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    if reasoning_level != DEFAULT_REASONING_LEVEL:
        body["reasoning_effort"] = reasoning_level
    return body


def _anthropic_body(
    model: str,
    prompt: str,
    reasoning_level: str,
    spec: ReasoningSpec,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "max_tokens": ANTHROPIC_MAX_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
    }
    if reasoning_level == DEFAULT_REASONING_LEVEL:
        return body
    if spec.mode == "anthropic_adaptive":
        if reasoning_level == "off":
            body["thinking"] = {"type": "disabled"}
        elif reasoning_level == "between_tools":
            body["thinking"] = {"type": "between_tools"}
        else:
            body["thinking"] = {"type": "adaptive"}
            body["output_config"] = {"effort": reasoning_level}
            body["max_tokens"] = _ANTHROPIC_ADAPTIVE_MAX_TOKENS.get(reasoning_level, 12288)
        return body
    if spec.mode in {"anthropic_budget", "anthropic_budget_effort"}:
        if reasoning_level == "off":
            body["thinking"] = {"type": "disabled"}
        else:
            budget = spec.budgets[reasoning_level]
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}
            body["max_tokens"] = budget + ANTHROPIC_MAX_TOKENS
            if spec.mode == "anthropic_budget_effort":
                body["output_config"] = {"effort": reasoning_level}
    return body


def _gemini_budget_max_output_tokens(reasoning_level: str, budget: int) -> int:
    if reasoning_level == "off":
        return DEFAULT_MAX_OUTPUT_TOKENS
    if reasoning_level == "low":
        return 8192
    if reasoning_level in {"medium", "dynamic"}:
        return 16384
    return 40960 if budget >= 32768 else 32768


def _gemini_body(
    prompt: str,
    reasoning_level: str,
    spec: ReasoningSpec,
) -> dict[str, Any]:
    generation_config: dict[str, Any] = {"maxOutputTokens": DEFAULT_MAX_OUTPUT_TOKENS}
    if reasoning_level != DEFAULT_REASONING_LEVEL:
        if spec.mode == "gemini_level":
            generation_config["thinkingConfig"] = {"thinkingLevel": reasoning_level.upper()}
            generation_config["maxOutputTokens"] = _GEMINI_LEVEL_MAX_OUTPUT_TOKENS.get(
                reasoning_level, 16384
            )
        elif spec.mode == "gemini_budget":
            budget = spec.budgets[reasoning_level]
            generation_config["thinkingConfig"] = {"thinkingBudget": budget}
            generation_config["maxOutputTokens"] = _gemini_budget_max_output_tokens(
                reasoning_level, budget
            )
    return {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": generation_config}


def _openai_prefers_chat(model: str) -> bool:
    name = model.lower()
    if name.startswith("ft:"):
        name = name[3:].split(":", 1)[0]
    if name.startswith("gpt-3.5"):
        return True
    if name == "gpt-4" or name.startswith("gpt-4-"):
        return True
    return name.startswith("chatgpt-4o-latest")


def _should_retry_openai_chat(err: _HttpStatus) -> bool:
    if err.status not in {400, 404}:
        return False
    message = _internal_error_message(err.payload)
    return "chat/completions" in message or "v1/chat" in message


def _should_retry_openai_responses(err: _HttpStatus) -> bool:
    if err.status not in {400, 404}:
        return False
    message = _internal_error_message(err.payload)
    return "v1/responses" in message or "/responses" in message


def _openai_responses_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise RuntimeError("OpenAI returned an invalid response")
    if payload.get("status") == "failed" or payload.get("error"):
        raise RuntimeError("OpenAI request failed")
    incomplete = payload.get("incomplete_details")
    if isinstance(incomplete, dict) and incomplete.get("reason") == "content_filter":
        raise RuntimeError("OpenAI blocked the response")
    if payload.get("status") == "incomplete":
        raise RuntimeError("OpenAI returned an incomplete explanation")
    chunks: list[str] = []
    blocked = False
    output = payload.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict):
                continue
            content = item.get("content")
            if not isinstance(content, list):
                continue
            for part in content:
                if not isinstance(part, dict):
                    continue
                part_type = part.get("type")
                if part_type == "refusal":
                    blocked = True
                elif part_type == "output_text" and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
    text = "".join(chunks).strip()
    if blocked and not text:
        raise RuntimeError("OpenAI blocked the response")
    if not text:
        raise RuntimeError("OpenAI returned an empty response")
    return text


def _openai_chat_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise RuntimeError("OpenAI returned an invalid response")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise RuntimeError("OpenAI returned an empty response")
    choice = choices[0]
    if choice.get("finish_reason") == "content_filter":
        raise RuntimeError("OpenAI blocked the response")
    if choice.get("finish_reason") == "length":
        raise RuntimeError("OpenAI returned an incomplete explanation")
    message = choice.get("message")
    if not isinstance(message, dict):
        raise RuntimeError("OpenAI returned an empty response")
    if isinstance(message.get("refusal"), str) and message["refusal"].strip():
        raise RuntimeError("OpenAI blocked the response")
    text = _coerce_text(message.get("content")).strip()
    if not text:
        raise RuntimeError("OpenAI returned an empty response")
    return text


def _anthropic_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise RuntimeError("Anthropic returned an invalid response")
    if payload.get("stop_reason") == "refusal":
        raise RuntimeError("Anthropic blocked the response")
    if payload.get("stop_reason") == "max_tokens":
        raise RuntimeError("Anthropic returned an incomplete explanation")
    content = payload.get("content")
    if not isinstance(content, list):
        raise RuntimeError("Anthropic returned an empty response")
    chunks: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            chunks.append(block["text"])
    text = "".join(chunks).strip()
    if not text:
        raise RuntimeError("Anthropic returned an empty response")
    return text


def _gemini_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise RuntimeError("Gemini returned an invalid response")
    feedback = payload.get("promptFeedback")
    if isinstance(feedback, dict):
        reason = feedback.get("blockReason")
        if isinstance(reason, str) and reason in _GEMINI_BLOCK_REASONS:
            raise RuntimeError("Gemini blocked the response")
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        raise RuntimeError("Gemini returned an empty response")
    candidate = candidates[0]
    finish = candidate.get("finishReason")
    if isinstance(finish, str) and finish in _GEMINI_BLOCKED_FINISH:
        raise RuntimeError("Gemini blocked the response")
    if finish == "MAX_TOKENS":
        raise RuntimeError("Gemini returned an incomplete explanation")
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise RuntimeError("Gemini returned an empty response")
    chunks: list[str] = []
    for part in parts:
        if not isinstance(part, dict) or part.get("thought") is True:
            continue
        if isinstance(part.get("text"), str):
            chunks.append(part["text"])
    text = "".join(chunks).strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response")
    return text


def _openai_is_text_model(model_id: str) -> bool:
    if not _MODEL_ID.fullmatch(model_id):
        return False
    lowered = model_id.lower()
    base = lowered[3:].split(":", 1)[0] if lowered.startswith("ft:") else lowered
    if any(token in base for token in _OPENAI_SKIP):
        return False
    return (
        base.startswith("gpt-")
        or base.startswith("chatgpt-")
        or base.startswith("o1")
        or base.startswith("o3")
        or base.startswith("o4")
        or base.startswith("ft:")
    )


def _gemini_text_model_id(row: Any) -> str | None:
    if not isinstance(row, dict):
        return None
    methods = row.get("supportedGenerationMethods")
    if not isinstance(methods, list) or "generateContent" not in methods:
        return None
    raw_name = row.get("baseModelId") or row.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None
    model_id = raw_name.strip()
    if model_id.startswith("models/"):
        model_id = model_id[len("models/"):]
    if not _MODEL_ID.fullmatch(model_id):
        return None
    lowered = model_id.lower()
    if any(token in lowered for token in _GEMINI_SKIP):
        return None
    return model_id


def _coerce_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        chunks: list[str] = []
        for part in value:
            if isinstance(part, str):
                chunks.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                chunks.append(part["text"])
        return "".join(chunks)
    return ""


def _with_query(url: str, query: dict[str, str]) -> str:
    return f"{url}?{urllib.parse.urlencode(query)}"


def _openai_http(url: str, headers: dict[str, str], body: dict[str, Any]) -> Any:
    try:
        return _http("POST", url, headers, body)
    except _HttpStatus as err:
        raise _public_http_error("OpenAI", err) from None


def _post_json(url: str, headers: dict[str, str], body: dict[str, Any], label: str) -> Any:
    return _request_json("POST", url, headers, body, label)


def _get_json(url: str, headers: dict[str, str], label: str) -> Any:
    return _request_json("GET", url, headers, None, label)


def _request_json(
    method: str,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any] | None,
    label: str,
) -> Any:
    try:
        return _http(method, url, headers, body)
    except _HttpStatus as err:
        raise _public_http_error(label, err) from None


def _http(
    method: str,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any] | None,
) -> Any:
    _assert_trusted_url(url)
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:
            status = int(getattr(response, "status", 200) or 200)
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            final_url = response.geturl()
    except urllib.error.HTTPError as err:
        try:
            status = int(err.code or 0)
            raw = err.read(MAX_RESPONSE_BYTES + 1) if err.fp is not None else b""
        finally:
            err.close()
        if 300 <= status < 400:
            raise RuntimeError("Provider API returned an unexpected redirect") from None
        raise _HttpStatus(status, _parse_json_or_none(raw)) from None
    except TimeoutError:
        raise RuntimeError("Provider request timed out") from None
    except urllib.error.URLError as err:
        if isinstance(getattr(err, "reason", None), TimeoutError):
            raise RuntimeError("Provider request timed out") from None
        raise RuntimeError("Provider network request failed") from None
    except OSError:
        raise RuntimeError("Provider network request failed") from None
    if final_url:
        _assert_trusted_url(final_url)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("Provider response was too large")
    if status < 200 or status >= 300:
        raise _HttpStatus(status, _parse_json_or_none(raw))
    payload = _parse_json_or_none(raw)
    if payload is None:
        raise RuntimeError("Provider returned an invalid response")
    return payload


def _assert_trusted_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in _TRUSTED_HOSTS:
        raise RuntimeError("Refusing untrusted provider endpoint")
    if parsed.username or parsed.password:
        raise RuntimeError("Refusing untrusted provider endpoint")


def _parse_json_or_none(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None


def _internal_error_message(payload: Any) -> str:
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"].lower()
        if isinstance(error, str):
            return error.lower()
        if isinstance(payload.get("message"), str):
            return payload["message"].lower()
    return ""


def _public_http_error(label: str, err: _HttpStatus) -> RuntimeError:
    if err.status:
        return RuntimeError(f"{label} request failed (HTTP {err.status})")
    return RuntimeError(f"{label} request failed")


__all__ = ["generate_text", "list_models"]
