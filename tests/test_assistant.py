import pytest

from core import assistant as assistant_module
from core.assistant import Assistant, is_clear, is_exit
from core.events import EventBus


@pytest.mark.parametrize("phrase", ["quit", "Goodbye JARVIS.", "bye", "bye for now", "stop!"])
def test_exit_phrases(phrase):
    assert is_exit(phrase)


@pytest.mark.parametrize("phrase", ["", "stop the music please", "goodbye to all my old habits forever", "what is quit"])
def test_not_exit_phrases(phrase):
    assert not is_exit(phrase)


def test_clear_phrases():
    assert is_clear("Please clear memory")
    assert not is_clear("what's the weather")


class FakeAgent:
    def __init__(self):
        self.seen, self.resets = [], 0

    def respond(self, text):
        self.seen.append(text)
        return f"echo: {text}"

    def reset(self):
        self.resets += 1


@pytest.fixture
def events(monkeypatch):
    bus = EventBus()
    monkeypatch.setattr(assistant_module, "bus", bus)
    received = []
    bus.subscribe(received.append)
    return received


def messages(events):
    return [(e["role"], e["text"]) for e in events if e["type"] == "message"]


def test_handle_replies_and_publishes_events(events):
    agent = FakeAgent()
    a = Assistant(agent=agent, voice_output=False)

    assert a.handle("  hello  ") is False
    assert agent.seen == ["hello"]
    assert messages(events) == [("user", "hello"), ("jarvis", "echo: hello")]
    statuses = [e["status"] for e in events if e["type"] == "status"]
    assert statuses == ["thinking", "speaking", "idle"]


def test_blank_input_is_ignored(events):
    agent = FakeAgent()
    assert Assistant(agent=agent, voice_output=False).handle("   ") is False
    assert agent.seen == [] and events == []


def test_exit_and_clear_commands_skip_the_llm(events):
    agent = FakeAgent()
    a = Assistant(agent=agent, voice_output=False)

    assert a.handle("reset") is False
    assert agent.resets == 1
    assert a.handle("goodbye jarvis") is True
    assert agent.seen == []
