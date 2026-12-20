"""
Shared test setup. Tests never touch the network, the microphone, the speaker,
Google, or the real LLM: every outside dependency is replaced with a fake.
"""

import os

# Set before config is imported anywhere, so tests never depend on a real .env.
# (load_dotenv() never overrides variables that are already set.)
os.environ.update({
    "OPENROUTER_API_KEY": "test-key",
    "VOICE_INPUT": "false",
    "VOICE_OUTPUT": "false",
    "BRIEFING_ON_STARTUP": "false",
    "HOST": "127.0.0.1",
    "ACCESS_TOKEN": "test-token-0123456789abcdef",
    "ACCESS_TOKEN_PATH": "/nonexistent/access_token",
    "TIMEZONE": "Asia/Kolkata",
    "LLM_FALLBACK_MODELS": "",
    "GOOGLE_TOKEN_PATH": "/nonexistent/token.json",
    "LOG_FILE": "",
    "DB_PATH": ":memory:",
})

import pytest  # noqa: E402

import tools as tool_plugins  # noqa: E402
from core import security, store, tools  # noqa: E402
from core.llm import LLMReply, ToolCall  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch):
    """Each test starts with an empty tool registry; real tool plugins are never loaded."""
    monkeypatch.setattr(tools, "_registry", {})
    monkeypatch.setattr(tool_plugins, "load_all", lambda: None)


@pytest.fixture(autouse=True)
def fresh_token(monkeypatch):
    """The cached access token is re-read in every test."""
    monkeypatch.setattr(security, "_token", None)


@pytest.fixture(autouse=True)
def fresh_store(monkeypatch):
    """Each test gets its own empty in-memory database as the process-wide store."""
    s = store.Store(":memory:")
    monkeypatch.setattr(store, "_store", s)
    yield s
    s.close()


class FakeLLM:
    """Stands in for LLMClient: returns scripted replies and records every request."""

    model = "fake-model"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[dict] = []

    def chat(self, messages, tools=None, tool_choice="auto", **_):
        self.requests.append({"messages": [dict(m) for m in messages], "tools": tools, "tool_choice": tool_choice})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def text(content: str, finish_reason: str = "stop") -> LLMReply:
    return LLMReply(content=content, finish_reason=finish_reason)


def calls(*specs: tuple[str, str]) -> LLMReply:
    """A reply asking for tools, e.g. calls(("get_weather", '{"city": "Pune"}'))."""
    return LLMReply(
        content="",
        tool_calls=[ToolCall(id=f"call_{i}", name=name, arguments=args) for i, (name, args) in enumerate(specs)],
        finish_reason="tool_calls",
    )
