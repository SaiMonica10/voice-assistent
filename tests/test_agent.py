import config
from core.agent import Agent
from core.llm import LLMQuotaError, LLMUnavailableError
from core.tools import tool
from tests.conftest import FakeLLM, calls, text


def roles(history):
    return [m["role"] for m in history]


def test_plain_answer_is_cleaned_and_saved():
    llm = FakeLLM(text("**Hello** there"))
    agent = Agent(llm=llm)

    assert agent.respond("hi") == "Hello there"
    assert agent.history == [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello there"}]
    assert llm.requests[0]["messages"][0]["role"] == "system"
    assert llm.requests[0]["tool_choice"] == "auto"


def test_tool_calls_run_and_results_go_back_to_the_model():
    @tool("Weather.")
    def get_weather(city: str) -> str:
        return f"Sunny in {city}"

    llm = FakeLLM(calls(("get_weather", '{"city": "Pune"}'), ("get_weather", '{"city": "Goa"}')), text("Sunny both."))
    agent = Agent(llm=llm)

    assert agent.respond("weather?") == "Sunny both."
    assert roles(agent.history) == ["user", "assistant", "tool", "tool", "assistant"]
    tool_messages = [m for m in agent.history if m["role"] == "tool"]
    assert [(m["tool_call_id"], m["content"]) for m in tool_messages] == [
        ("call_0", "Sunny in Pune"), ("call_1", "Sunny in Goa"),
    ]
    assert llm.requests[0]["tools"][0]["function"]["name"] == "get_weather"


def test_last_step_forces_an_answer(monkeypatch):
    monkeypatch.setattr(config, "MAX_AGENT_STEPS", 2)

    @tool("Loop.")
    def loop() -> str:
        return "again"

    # The model keeps asking for tools; on the final step its tool calls are ignored.
    llm = FakeLLM(calls(("loop", "{}")), calls(("loop", "{}")))
    agent = Agent(llm=llm)

    assert agent.respond("go") == "Could you rephrase that?"
    assert [r["tool_choice"] for r in llm.requests] == ["auto", "none"]
    assert agent.history[-1]["role"] == "assistant"


def test_empty_reply_cut_off_by_length_explains_itself():
    agent = Agent(llm=FakeLLM(text("<think>long...</think>", finish_reason="length")))
    assert "more thinking" in agent.respond("hard question")


def test_llm_failure_mid_turn_rolls_back_the_whole_turn():
    @tool("Weather.")
    def get_weather(city: str) -> str:
        return "Sunny"

    llm = FakeLLM(
        text("First answer."),
        calls(("get_weather", '{"city": "Pune"}')),
        LLMUnavailableError("down"),
    )
    agent = Agent(llm=llm)
    agent.respond("first")
    before = list(agent.history)

    assert agent.respond("weather?") == LLMUnavailableError.user_message
    assert agent.history == before   # no dangling user message or half tool exchange


def test_quota_error_message_is_spoken():
    agent = Agent(llm=FakeLLM(LLMQuotaError("per-day", resets_at="5:30 AM")))
    assert agent.respond("hi") == "I've used up today's free requests to my brain. It resets at 5:30 AM."
    assert agent.history == []


def test_history_is_trimmed_at_user_turns(monkeypatch):
    monkeypatch.setattr(config, "MAX_HISTORY_TURNS", 2)

    @tool("Ping.")
    def ping() -> str:
        return "pong"

    llm = FakeLLM(text("a1"), calls(("ping", "{}")), text("a2"), text("a3"))
    agent = Agent(llm=llm)
    for q in ("q1", "q2", "q3"):
        agent.respond(q)

    assert agent.history[0] == {"role": "user", "content": "q2"}
    assert roles(agent.history) == ["user", "assistant", "tool", "assistant", "user", "assistant"]


def test_reset_clears_history():
    agent = Agent(llm=FakeLLM(text("hi")))
    agent.respond("hello")
    agent.reset()
    assert agent.history == []
