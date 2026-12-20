import time
from typing import Annotated, Literal

import pytest

import config
from core import tools
from core.tools import tool


def test_schema_is_built_from_signature():
    @tool("Get weather.")
    def get_weather(
        city: Annotated[str, "City name."],
        days: int = 1,
        units: Literal["metric", "imperial"] = "metric",
        detailed: bool | None = None,
    ) -> str:
        return ""

    params = tools.available()[0].schema()["function"]["parameters"]
    assert params["required"] == ["city"]
    assert params["properties"] == {
        "city": {"type": "string", "description": "City name."},
        "days": {"type": "integer"},
        "units": {"type": "string", "enum": ["metric", "imperial"]},
        "detailed": {"type": "boolean"},
    }


def test_duplicate_tool_names_are_rejected():
    @tool("First.", name="dup")
    def a() -> str:
        return ""

    with pytest.raises(ValueError, match="unique"):
        @tool("Second.", name="dup")
        def b() -> str:
            return ""


def test_disabled_and_crashing_availability_checks_hide_tools():
    @tool("Off.", enabled=lambda: False)
    def off() -> str:
        return ""

    @tool("Broken check.", enabled=lambda: 1 / 0)
    def broken() -> str:
        return ""

    @tool("On.")
    def on() -> str:
        return ""

    assert [t.name for t in tools.available()] == ["on"]
    assert tools.execute("off", "{}") == "Tool 'off' is not available."


def test_arguments_are_coerced():
    @tool("Echo.")
    def echo(n: int, ratio: float, flag: bool, mode: Literal["Fast", "Slow"], label: str) -> str:
        return repr((n, ratio, flag, mode, label))

    result = tools.execute("echo", '{"n": "5", "ratio": "0.5", "flag": "yes", "mode": "fast", "label": 7, "invented": 1}')
    assert result == repr((5, 0.5, True, "Fast", "7"))


@pytest.mark.parametrize("raw, message", [
    ("{not json", "not valid JSON"),
    ("[1, 2]", "must be a JSON object"),
    ("{}", "missing required argument(s): n"),
    ('{"n": "abc"}', "n should be integer"),
])
def test_bad_arguments_are_reported_not_raised(raw, message):
    @tool("Needs n.")
    def needs_n(n: int) -> str:
        return "ok"

    assert message in tools.execute("needs_n", raw)


def test_bad_enum_value_is_reported():
    @tool("Pick.")
    def pick(mode: Literal["a", "b"]) -> str:
        return mode

    assert "must be one of ['a', 'b']" in tools.execute("pick", '{"mode": "c"}')


def test_tool_exceptions_become_messages():
    @tool("Explodes.")
    def explode() -> str:
        raise RuntimeError("boom")

    assert tools.execute("explode", "") == "Tool 'explode' failed: boom"
    assert tools.execute("missing", "{}") == "Tool 'missing' is not available."


def test_output_is_truncated_and_empty_output_says_done(monkeypatch):
    monkeypatch.setattr(config, "MAX_TOOL_OUTPUT_CHARS", 10)

    @tool("Long.")
    def long() -> str:
        return "x" * 50

    @tool("Silent.")
    def silent() -> None:
        return None

    assert tools.execute("long", None) == "x" * 10 + "\n…(truncated)"
    assert tools.execute("silent", None) == "Done."


def test_execute_many_keeps_order_and_times_out(monkeypatch):
    monkeypatch.setattr(config, "TOOL_TIMEOUT_SECONDS", 0.2)

    @tool("Slow.")
    def slow() -> str:
        time.sleep(1)
        return "late"

    @tool("Fast.")
    def fast(x: int) -> str:
        return f"fast {x}"

    results = tools.execute_many([("fast", '{"x": 1}'), ("slow", "{}"), ("fast", {"x": 2})])
    assert results[0] == "fast 1"
    assert "timed out" in results[1]
    assert results[2] == "fast 2"
