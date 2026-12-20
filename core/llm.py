"""
core/llm.py — the one place JARVIS talks to the language model.

OpenRouter speaks the OpenAI API, so this wraps the `openai` SDK pointed at
OpenRouter. Everything provider-specific lives here: switching model is a
.env change (LLM_MODEL), switching provider means editing only this file.

Robustness for free-tier models:
  • short rate limits (per minute) and brief outages are retried with backoff
  • the per-day free cap is NOT retried (it can't succeed); it raises
    LLMQuotaError with the time the limit resets
  • every failure becomes an LLMError whose .user_message is safe to speak
"""

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import openai

import config

log = logging.getLogger(__name__)

# A rate-limit wait longer than this isn't worth it in a voice conversation
_MAX_RATE_LIMIT_WAIT_SECONDS = 8


# ─── Errors (each carries a message JARVIS can say out loud) ─────────────────
class LLMError(Exception):
    user_message = "Hit a snag reaching my brain. Try again in a moment."


class LLMRateLimitError(LLMError):
    user_message = "Too many requests at once — give me a few seconds and ask again."


class LLMQuotaError(LLMError):
    def __init__(self, detail: str, resets_at: str | None = None):
        super().__init__(detail)
        when = f" It resets at {resets_at}." if resets_at else ""
        self.user_message = f"I've used up today's free requests to my brain.{when}"


class LLMAuthError(LLMError):
    user_message = "My OpenRouter key isn't working. Check OPENROUTER_API_KEY in the .env file."


class LLMModelError(LLMError):
    user_message = "The AI model I'm set to use isn't available. Check LLM_MODEL in the .env file."


class LLMUnavailableError(LLMError):
    user_message = "My brain service isn't responding right now. Try again in a minute."


# ─── Response type ────────────────────────────────────────────────────────────
@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str   # JSON string, exactly as the model produced it


@dataclass
class LLMReply:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None


# ─── Client ───────────────────────────────────────────────────────────────────
class LLMClient:
    def __init__(self, model: str = config.LLM_MODEL, fallback_models: list[str] | None = None):
        self.model = model
        self.fallback_models = config.LLM_FALLBACK_MODELS if fallback_models is None else fallback_models
        self._client = openai.OpenAI(
            api_key=config.OPENROUTER_API_KEY or "missing",  # validate_config() reports a missing key
            base_url=config.OPENROUTER_BASE_URL,
            timeout=config.LLM_TIMEOUT_SECONDS,
            max_retries=0,   # retries are handled below, where daily caps can be told apart
            default_headers={"X-Title": config.JARVIS_NAME},
        )

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             tool_choice: str = "auto", max_tokens: int = config.LLM_MAX_TOKENS,
             temperature: float = 0.7) -> LLMReply:
        request = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if tools:
            request["tools"] = tools
            request["tool_choice"] = tool_choice
        if self.fallback_models:
            request["extra_body"] = {"models": [self.model, *self.fallback_models]}

        attempt = 0
        while True:
            try:
                return self._parse(self._client.chat.completions.create(**request))
            except Exception as e:
                error = self._classify(e)
                retryable = isinstance(error, (LLMRateLimitError, LLMUnavailableError))
                wait = getattr(error, "retry_after", None) or 2 ** attempt
                if not retryable or attempt >= config.LLM_MAX_RETRIES or wait > _MAX_RATE_LIMIT_WAIT_SECONDS:
                    raise error from e
                attempt += 1
                log.info(f"  ⏳ LLM {type(error).__name__}: retry {attempt}/{config.LLM_MAX_RETRIES} in {wait:.0f}s")
                time.sleep(wait)

    @staticmethod
    def _parse(response) -> LLMReply:
        if not getattr(response, "choices", None):
            raise _Retryable("empty response (no choices)")
        choice = response.choices[0]
        message = choice.message
        calls = [
            ToolCall(id=tc.id, name=tc.function.name, arguments=tc.function.arguments or "{}")
            for tc in (message.tool_calls or [])
            if getattr(tc, "function", None)
        ]
        return LLMReply(content=message.content or "", tool_calls=calls, finish_reason=choice.finish_reason)

    @staticmethod
    def _classify(e: Exception) -> LLMError:
        if isinstance(e, LLMError):
            return e
        if isinstance(e, _Retryable):
            return LLMUnavailableError(str(e))
        if isinstance(e, (openai.APITimeoutError, openai.APIConnectionError)):
            return LLMUnavailableError(str(e))

        if isinstance(e, openai.APIStatusError):
            status, text = e.status_code, str(e)
            headers = e.response.headers if e.response is not None else {}
            if status == 429:
                if "per-day" in text or "per day" in text.lower():
                    return LLMQuotaError(text, _format_reset(headers.get("X-RateLimit-Reset")))
                err = LLMRateLimitError(text)
                err.retry_after = _seconds_until_reset(headers)
                return err
            if status == 402:
                return LLMQuotaError(text)
            if status in (401, 403):
                return LLMAuthError(text)
            if status == 404:
                return LLMModelError(text)
            if status >= 500:
                return LLMUnavailableError(text)
            return LLMError(text)   # 400 etc.: our request was wrong — retrying won't help

        return LLMError(f"{type(e).__name__}: {e}")


class _Retryable(Exception):
    """A 200 response that was unusable (e.g. no choices)."""


def _seconds_until_reset(headers) -> float | None:
    if headers.get("retry-after"):
        try:
            return float(headers["retry-after"])
        except ValueError:
            pass
    reset_ms = headers.get("X-RateLimit-Reset")
    if reset_ms:
        try:
            return max(1.0, int(reset_ms) / 1000 - time.time())
        except ValueError:
            pass
    return None


def _format_reset(reset_ms: str | None) -> str | None:
    if not reset_ms:
        return None
    try:
        when = datetime.fromtimestamp(int(reset_ms) / 1000, ZoneInfo(config.TIMEZONE))
    except (ValueError, OSError):
        return None
    return when.strftime("%I:%M %p").lstrip("0")
