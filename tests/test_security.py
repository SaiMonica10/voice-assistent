import os
import stat

import pytest

import config
from core import security
from core.agent import Agent, confirmation_answer
from core.tools import confirmation_prompt, tool
from tests.conftest import FakeLLM, calls, text


# ─── Access token ─────────────────────────────────────────────────────────────
def test_generated_token_is_strong_private_and_stable(tmp_path, monkeypatch):
    path = tmp_path / "data" / "access_token"
    monkeypatch.setattr(config, "ACCESS_TOKEN", "")
    monkeypatch.setattr(config, "ACCESS_TOKEN_PATH", str(path))

    token = security.access_token()
    assert len(token) >= 40
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600   # only this user can read it

    monkeypatch.setattr(security, "_token", None)          # a restart reads the same token
    assert security.access_token() == token


def test_origin_check():
    assert security.origin_allowed(None, "localhost:8000")                    # non-browser client
    assert security.origin_allowed("http://localhost:8000", "localhost:8000")
    assert security.origin_allowed("https://mac.tail1234.ts.net", "mac.tail1234.ts.net")
    assert not security.origin_allowed("https://evil.example", "localhost:8000")
    assert not security.origin_allowed("http://localhost:9999", "localhost:8000")
    assert not security.origin_allowed("null", "localhost:8000")


def test_allowed_origins_for_proxies(monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_ORIGINS", ["https://mac.tail1234.ts.net"])
    assert security.origin_allowed("https://mac.tail1234.ts.net/", "127.0.0.1:8000")
    assert not security.origin_allowed("https://evil.example", "127.0.0.1:8000")


def test_rate_limiter(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    limiter = security.RateLimiter(limit=2, window=60)
    assert limiter.allow() and limiter.allow()
    assert not limiter.allow()
    now[0] = 61
    assert limiter.allow()


# ─── Confirmation of sensitive actions ────────────────────────────────────────
@pytest.mark.parametrize("said, expected", [
    ("yes", "yes"), ("Yes, JARVIS.", "yes"), ("go ahead!", "yes"), ("OK", "yes"),
    ("no", "no"), ("Don't.", "no"), ("cancel", "no"),
    ("yes but at 5pm", None), ("what's the weather", None), ("", None),
])
def test_confirmation_answers(said, expected):
    assert confirmation_answer(said) == expected


@pytest.fixture
def deleted():
    log = []

    @tool("Delete an event.", confirm="delete '{title}'")
    def delete_event(title: str) -> str:
        log.append(title)
        return f"Deleted {title}."

    @tool("Harmless.")
    def lookup() -> str:
        return "looked up"

    return log


def test_sensitive_tool_waits_for_yes(deleted):
    llm = FakeLLM(calls(("delete_event", '{"title": "Standup"}'), ("lookup", "{}")))
    agent = Agent(llm=llm)

    assert agent.respond("delete standup") == "Just to confirm: shall I delete 'Standup'? Yes or no?"
    assert deleted == []                      # nothing deleted yet
    tool_results = [m["content"] for m in agent.history if m["role"] == "tool"]
    assert tool_results == ["Not done: waiting for the user to confirm.", "looked up"]   # harmless one ran

    assert agent.respond("yes") == "Deleted Standup."
    assert deleted == ["Standup"]
    assert len(llm.requests) == 1             # the "yes" was handled without asking the model


def test_no_cancels(deleted):
    agent = Agent(llm=FakeLLM(calls(("delete_event", '{"title": "Standup"}'))))
    agent.respond("delete standup")
    assert agent.respond("no") == "Okay, I won't."
    assert deleted == []


def test_anything_else_drops_the_action(deleted):
    llm = FakeLLM(calls(("delete_event", '{"title": "Standup"}')), text("Sunny."), text("Hmm?"))
    agent = Agent(llm=llm)
    agent.respond("delete standup")
    assert agent.respond("actually, what's the weather") == "Sunny."
    assert agent.respond("yes") == "Hmm?"     # too late: goes to the model, deletes nothing
    assert deleted == []


def test_confirmation_expires(deleted, monkeypatch):
    agent = Agent(llm=FakeLLM(calls(("delete_event", '{"title": "Standup"}')), text("Yes to what?")))
    agent.respond("delete standup")
    monkeypatch.setattr(config, "CONFIRMATION_TIMEOUT_SECONDS", -1)
    assert agent.respond("yes") == "Yes to what?"
    assert deleted == []


def test_model_cannot_confirm_for_the_user(deleted):
    # A web page tricked the model into deleting. The turn stops at the question; nothing runs,
    # and the model gets no further step in which to "answer" for the user.
    llm = FakeLLM(calls(("delete_event", '{"title": "Standup"}')))
    agent = Agent(llm=llm)
    agent.respond("summarize this page")
    assert deleted == [] and agent.pending is not None
    assert len(llm.requests) == 1


def test_reset_forgets_pending_actions(deleted):
    agent = Agent(llm=FakeLLM(calls(("delete_event", '{"title": "Standup"}')), text("?")))
    agent.respond("delete standup")
    agent.reset()
    agent.respond("yes")
    assert deleted == []


def test_confirmation_prompts_for_real_tools():
    import importlib

    from core import tools as registry
    for module in ("tools.calendar_tool", "tools.system_control"):
        importlib.import_module(module)
    registry._registry.clear()   # re-register the real tools into this test's empty registry
    for module in ("tools.calendar_tool", "tools.system_control"):
        importlib.reload(importlib.import_module(module))
    for name in ("add_calendar_event", "delete_calendar_event", "open_url"):
        registry._registry[name].enabled = lambda: True   # no Google sign-in or macOS needed

    assert confirmation_prompt("delete_calendar_event", '{"event_description": "team sync"}') == \
        "cancel your calendar event matching 'team sync'"
    assert confirmation_prompt("open_url", '{"url": "evil.example"}') == "open evil.example in your browser"
    invite = confirmation_prompt("add_calendar_event", '{"summary": "Lunch", "start_datetime": "2026-12-21T13:00",'
                                                       ' "end_datetime": "2026-12-21T14:00", "attendees": "a@b.com"}')
    assert invite.endswith("and send invites to a@b.com")
    assert confirmation_prompt("open_url", "{}") is None   # invalid call: execute() reports the error
