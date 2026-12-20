import logging
import sqlite3

from core import log as logging_setup
from core.agent import Agent
from core.store import Store
from core.tools import tool
from tests.conftest import FakeLLM, calls, text


def test_history_round_trips_through_a_file(tmp_path):
    db = str(tmp_path / "data" / "jarvis.db")   # the folder is created on demand
    history = [
        {"role": "user", "content": "héllo"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function",
                                                               "function": {"name": "x", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "result"},
        {"role": "assistant", "content": "done"},
    ]
    s = Store(db)
    s.save_history(history)
    s.save_history(history)   # saving replaces, never duplicates
    s.close()

    reopened = Store(db)
    assert reopened.load_history() == history
    reopened.close()


def test_unreadable_or_invalid_history_starts_fresh(tmp_path):
    db = str(tmp_path / "jarvis.db")
    Store(db).close()
    with sqlite3.connect(db) as raw:
        raw.execute("INSERT INTO messages (position, data) VALUES (0, 'not json')")
    assert Store(db).load_history() == []

    s = Store(":memory:")
    s.save_history([{"role": "tool", "content": "orphan"}])   # must start with a user message
    assert s.load_history() == []


def test_announced_events_and_pruning():
    s = Store(":memory:")
    s.mark_announced("e1", "2026-12-01")
    s.mark_announced("e1", "2026-12-01")   # idempotent
    assert s.was_announced("e1", "2026-12-01")
    assert not s.was_announced("e1", "2026-12-02")

    s.mark_announced("e2", "2026-12-20")   # more than a week later: old rows are pruned
    assert not s.was_announced("e1", "2026-12-01")
    assert s.was_announced("e2", "2026-12-20")


def test_agent_remembers_the_conversation_after_a_restart(tmp_path):
    @tool("Ping.")
    def ping() -> str:
        return "pong"

    db = str(tmp_path / "jarvis.db")
    first = Agent(llm=FakeLLM(calls(("ping", "{}")), text("pong it is")), store=Store(db))
    first.respond("ping please")
    first.store.close()

    llm = FakeLLM(text("You asked me to ping."))
    second = Agent(llm=llm, store=Store(db))
    assert second.history == first.history
    second.respond("what did I ask?")
    sent = [m.get("content") for m in llm.requests[0]["messages"]]
    assert "ping please" in sent and "pong it is" in sent


def test_reset_is_saved(fresh_store):
    agent = Agent(llm=FakeLLM(text("hi")))
    agent.respond("hello")
    assert fresh_store.load_history()
    agent.reset()
    assert fresh_store.load_history() == []


def test_failed_save_does_not_break_the_conversation(fresh_store):
    agent = Agent(llm=FakeLLM(text("still here")))
    fresh_store.close()   # every write now fails
    assert agent.respond("hello") == "still here"


def test_unexpected_error_rolls_back_the_turn(fresh_store):
    agent = Agent(llm=FakeLLM(RuntimeError("bug")))
    assert agent.respond("hello") == "Something broke on my end. Try that again?"
    assert agent.history == []


def test_log_setup_writes_tracebacks_to_the_file(tmp_path, monkeypatch):
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(logging_setup, "_configured", False)
    log_file = tmp_path / "logs" / "jarvis.log"

    logging_setup.setup(level="INFO", log_file=str(log_file))
    try:
        raise ValueError("kaboom")
    except ValueError:
        logging.getLogger("jarvis.test").exception("something failed")
    for handler in root.handlers:
        handler.flush()
        handler.close()

    content = log_file.read_text()
    assert "ERROR" in content and "jarvis.test: something failed" in content
    assert "ValueError: kaboom" in content   # the traceback is in the file
