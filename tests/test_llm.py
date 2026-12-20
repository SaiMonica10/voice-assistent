import time
from types import SimpleNamespace

import httpx
import openai
import pytest

import config
from core import llm as llm_module
from core.llm import (
    LLMAuthError, LLMClient, LLMError, LLMModelError, LLMQuotaError,
    LLMRateLimitError, LLMUnavailableError,
)

REQUEST = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")


def status_error(status: int, message: str = "error", headers: dict | None = None) -> openai.APIStatusError:
    response = httpx.Response(status, headers=headers or {}, request=REQUEST)
    return openai.APIStatusError(message, response=response, body=None)


def completion(content="hi", tool_calls=None, finish_reason="stop"):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish_reason)])


@pytest.fixture
def client(monkeypatch):
    """An LLMClient whose HTTP call is scripted; sleeping is recorded, not done."""
    c = LLMClient(model="test/model", fallback_models=[])
    c.script = []
    c.sent = []
    c.slept = []

    def create(**request):
        c.sent.append(request)
        item = c.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(c._client.chat.completions, "create", create)
    monkeypatch.setattr(llm_module.time, "sleep", c.slept.append)
    monkeypatch.setattr(config, "LLM_MAX_RETRIES", 2)
    return c


def test_parses_text_and_tool_calls(client):
    tc = SimpleNamespace(id="c1", function=SimpleNamespace(name="get_weather", arguments=None))
    client.script = [completion(content=None, tool_calls=[tc], finish_reason="tool_calls")]

    reply = client.chat([{"role": "user", "content": "hi"}], tools=[{"type": "function"}], tool_choice="none")

    assert reply.content == ""
    assert [(c.id, c.name, c.arguments) for c in reply.tool_calls] == [("c1", "get_weather", "{}")]
    assert client.sent[0]["tool_choice"] == "none"
    assert "extra_body" not in client.sent[0]


def test_no_tools_means_no_tool_fields(client):
    client.script = [completion()]
    client.chat([{"role": "user", "content": "hi"}])
    assert "tools" not in client.sent[0] and "tool_choice" not in client.sent[0]


def test_fallback_models_are_sent(client):
    client.fallback_models = ["backup/one"]
    client.script = [completion()]
    client.chat([])
    assert client.sent[0]["extra_body"] == {"models": ["test/model", "backup/one"]}


def test_transient_errors_are_retried_with_backoff(client):
    # a 503, then a 200 with no choices (unusable), then success
    client.script = [status_error(503), SimpleNamespace(choices=[]), completion("ok")]

    assert client.chat([]).content == "ok"
    assert client.slept == [1, 2]


def test_gives_up_after_max_retries(client):
    client.script = [status_error(500)] * 3
    with pytest.raises(LLMUnavailableError):
        client.chat([])
    assert len(client.sent) == 3


def test_rate_limit_waits_for_retry_after(client):
    client.script = [status_error(429, "slow down", {"retry-after": "3"}), completion("ok")]
    assert client.chat([]).content == "ok"
    assert client.slept == [3.0]


def test_long_rate_limit_wait_is_not_worth_it(client):
    client.script = [status_error(429, "slow down", {"retry-after": "60"})]
    with pytest.raises(LLMRateLimitError):
        client.chat([])
    assert client.slept == []


def test_daily_quota_is_not_retried_and_says_when_it_resets(client):
    reset_ms = str(int((time.time() + 3600) * 1000))
    client.script = [status_error(429, "Rate limit exceeded: free-models-per-day", {"X-RateLimit-Reset": reset_ms})]

    with pytest.raises(LLMQuotaError) as info:
        client.chat([])
    assert len(client.sent) == 1
    assert "It resets at" in info.value.user_message


@pytest.mark.parametrize("error, expected", [
    (status_error(402), LLMQuotaError),
    (status_error(401), LLMAuthError),
    (status_error(403), LLMAuthError),
    (status_error(404), LLMModelError),
    (status_error(400), LLMError),
    (openai.APIConnectionError(request=REQUEST), LLMUnavailableError),
    (openai.APITimeoutError(request=REQUEST), LLMUnavailableError),
    (RuntimeError("weird"), LLMError),
])
def test_errors_are_classified(client, error, expected):
    client.script = [error] * 3
    with pytest.raises(expected) as info:
        client.chat([])
    assert type(info.value) is expected
    assert info.value.user_message   # always something safe to say aloud
