"""
core/tools.py — the tool registry: how JARVIS gets new abilities.

To add a tool, put a decorated function in any file under tools/ (it is
discovered automatically, no other file needs to change):

    from typing import Annotated, Literal
    from core.tools import tool

    @tool("Get the current weather for a city.")
    def get_weather(city: Annotated[str, "City name, e.g. 'Mumbai'."]) -> str:
        ...
        return "28°C and humid in Mumbai."

The schema the LLM sees is generated from the function signature:
  • parameters without a default are required
  • str / int / float / bool become JSON types; Literal["a", "b"] becomes an enum
  • Annotated[type, "text"] gives the parameter its description
  • enabled=<callable> hides the tool when it can't work (missing key, wrong OS)
  • confirm="delete '{title}'" (or a function of the arguments returning that
    text) makes the tool wait for the user's "yes" before it runs. Use it for
    anything that changes or deletes data, contacts other people, or opens
    something outside JARVIS. Enforced by the agent, not by the prompt, so the
    model and text inside web pages can't skip it.

A tool returns a string for the LLM to read. It may raise: the error is
caught and reported to the LLM instead of crashing the conversation.
"""

import inspect
import json
import logging
import types
import typing
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Annotated, Any, Callable, Literal, get_args, get_origin

import config

log = logging.getLogger(__name__)

_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


@dataclass
class Tool:
    name: str
    description: str
    func: Callable[..., str]
    parameters: dict              # JSON schema for the arguments
    arg_types: dict[str, type]    # Python type per argument, for coercion
    enabled: Callable[[], bool]
    confirm: str | Callable[..., str] | None = None   # what the user is asked to approve

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


_registry: dict[str, Tool] = {}
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tool")


def tool(description: str, *, name: str | None = None, enabled: Callable[[], bool] | None = None,
         confirm: str | Callable[..., str] | None = None):
    """Register a function as a tool the LLM can call. The function itself is returned unchanged."""
    def register(func: Callable[..., str]) -> Callable[..., str]:
        spec = _build_tool(func, name or func.__name__, description, enabled or (lambda: True))
        spec.confirm = confirm
        existing = _registry.get(spec.name)
        if existing and existing.func is not func:
            raise ValueError(f"Two tools are named '{spec.name}'. Tool names must be unique.")
        _registry[spec.name] = spec
        return func
    return register


def available() -> list[Tool]:
    """Tools that are registered and currently usable."""
    return [t for t in _registry.values() if _is_enabled(t)]


def _is_enabled(t: Tool) -> bool:
    try:
        return bool(t.enabled())
    except Exception as e:
        log.warning(f"⚠️  Tool '{t.name}' availability check failed: {e}", exc_info=True)
        return False


def schemas() -> list[dict]:
    return [t.schema() for t in available()]


def execute_many(calls: list[tuple[str, str | dict]]) -> list[str]:
    """Run tool calls in parallel; returns one result string per call, in order."""
    futures = [_executor.submit(execute, name, args) for name, args in calls]
    results = []
    for (name, _), future in zip(calls, futures):
        try:
            results.append(future.result(timeout=config.TOOL_TIMEOUT_SECONDS))
        except FutureTimeout:
            results.append(f"Tool '{name}' timed out after {config.TOOL_TIMEOUT_SECONDS:.0f} seconds.")
    return results


def confirmation_prompt(name: str, raw_args: str | dict | None) -> str | None:
    """If this call must be approved by the user first, what to ask them; else None.
    Calls with invalid arguments return None: execute() reports the error instead."""
    spec = _registry.get(name)
    if spec is None or spec.confirm is None or not _is_enabled(spec):
        return None
    kwargs = _parse_args(spec, raw_args)
    if isinstance(kwargs, str):
        return None
    try:
        if callable(spec.confirm):
            return spec.confirm(**kwargs)
        return spec.confirm.format_map(_Blank(kwargs))
    except Exception:
        # Never let a broken prompt template turn into "run without asking"
        return f"run {name} with {kwargs}"


class _Blank(dict):
    def __missing__(self, key):
        return ""


def execute(name: str, raw_args: str | dict | None) -> str:
    """Validate arguments, run one tool, and always return a string."""
    spec = _registry.get(name)
    if spec is None or not _is_enabled(spec):
        return f"Tool '{name}' is not available."

    kwargs = _parse_args(spec, raw_args)
    if isinstance(kwargs, str):
        return kwargs

    log.info(f"  🔧 {name}({kwargs})")
    try:
        result = spec.func(**kwargs)
    except Exception as e:
        log.error(f"  ❌ {name} failed: {e}", exc_info=True)
        return f"Tool '{name}' failed: {e}"

    text = "" if result is None else str(result)
    if len(text) > config.MAX_TOOL_OUTPUT_CHARS:
        text = text[: config.MAX_TOOL_OUTPUT_CHARS] + "\n…(truncated)"
    return text or "Done."


# ─── Internals ────────────────────────────────────────────────────────────────
def _parse_args(spec: Tool, raw_args: str | dict | None) -> dict | str:
    """Validated keyword arguments, or an error message for the LLM."""
    name = spec.name
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) and raw_args.strip() else (raw_args or {})
    except json.JSONDecodeError:
        return f"Arguments for '{name}' were not valid JSON: {raw_args!r}. Call it again with valid JSON."
    if not isinstance(args, dict):
        return f"Arguments for '{name}' must be a JSON object."
    try:
        return _coerce_args(spec, args)
    except ValueError as e:
        return f"Bad arguments for '{name}': {e}"


def _build_tool(func, name, description, enabled) -> Tool:
    hints = typing.get_type_hints(func, include_extras=True)
    properties, required, arg_types = {}, [], {}

    for param in inspect.signature(func).parameters.values():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        base, desc = _unwrap(hints.get(param.name, str))
        prop = _json_schema_for(base)
        if desc:
            prop["description"] = desc
        properties[param.name] = prop
        arg_types[param.name] = base
        if param.default is inspect.Parameter.empty:
            required.append(param.name)

    return Tool(
        name=name,
        description=description,
        func=func,
        parameters={"type": "object", "properties": properties, "required": required},
        arg_types=arg_types,
        enabled=enabled,
    )


def _unwrap(hint) -> tuple[Any, str]:
    """Strip Annotated[...] and Optional[...] → (base type, description)."""
    desc = ""
    while True:
        if get_origin(hint) is Annotated:
            hint, *meta = get_args(hint)
            desc = desc or next((m for m in meta if isinstance(m, str)), "")
        elif get_origin(hint) in (typing.Union, types.UnionType):
            non_none = [a for a in get_args(hint) if a is not type(None)]
            hint = non_none[0] if non_none else str
        else:
            return hint, desc


def _json_schema_for(base) -> dict:
    if get_origin(base) is Literal:
        values = list(get_args(base))
        return {"type": _JSON_TYPES.get(type(values[0]), "string"), "enum": values}
    return {"type": _JSON_TYPES.get(base, "string")}


def _coerce_args(spec: Tool, args: dict) -> dict:
    """Fix the small type slips LLMs make ("5" for 5) and drop invented arguments."""
    kwargs = {}
    for key, value in args.items():
        if key not in spec.arg_types:
            continue  # model invented an argument; ignore it rather than crash
        kwargs[key] = value if value is None else _coerce(value, spec.arg_types[key], key)

    missing = [p for p in spec.parameters["required"] if kwargs.get(p) is None]
    if missing:
        raise ValueError(f"missing required argument(s): {', '.join(missing)}")
    return kwargs


def _coerce(value, target, key):
    if get_origin(target) is Literal:
        allowed = get_args(target)
        if value in allowed:
            return value
        lowered = str(value).strip().lower()
        for option in allowed:
            if str(option).lower() == lowered:
                return option
        raise ValueError(f"{key} must be one of {list(allowed)}")
    try:
        if target is bool:
            return value if isinstance(value, bool) else str(value).strip().lower() in {"true", "1", "yes"}
        if target is int:
            return value if isinstance(value, int) else int(float(value))
        if target is float:
            return float(value)
        if target is str:
            return value if isinstance(value, str) else str(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} should be {_JSON_TYPES.get(target, target)}, got {value!r}")
    return value
