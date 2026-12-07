"""
core/agent.py — the reasoning loop (ReAct: reason → call tools → observe → answer).

One call to respond() is one conversation turn:
  1. send the conversation + available tools to the LLM
  2. if it asks for tools, run them (in parallel) and send the results back
  3. repeat until it answers in plain text (at most MAX_AGENT_STEPS LLM calls)

If the LLM fails mid-turn, the turn is rolled back so the saved history never
contains half a tool exchange (which would break every later request).
"""

import config
import tools as tool_plugins
from core import tools
from core.llm import LLMClient, LLMError
from core.prompt import system_prompt
from core.text import clean_reply


class Agent:
    def __init__(self, llm: LLMClient | None = None):
        tool_plugins.load_all()
        self.llm = llm or LLMClient()
        self.history: list[dict] = []   # user / assistant / tool messages (no system prompt)
        names = ", ".join(t.name for t in tools.available()) or "none"
        print(f"✅ {config.JARVIS_NAME} brain online: {self.llm.model} via OpenRouter")
        print(f"   Tools: {names}")

    def respond(self, user_text: str) -> str:
        turn_start = len(self.history)
        self.history.append({"role": "user", "content": user_text})
        try:
            reply = self._run_turn()
        except LLMError as e:
            print(f"❌ LLM error ({type(e).__name__}): {str(e)[:200]}")
            del self.history[turn_start:]
            return e.user_message
        self._trim_history()
        return reply

    def reset(self):
        self.history.clear()
        print("🧹 Conversation history cleared.")

    # ─── Internals ────────────────────────────────────────────────────────────
    def _run_turn(self) -> str:
        for step in range(config.MAX_AGENT_STEPS):
            final_step = step == config.MAX_AGENT_STEPS - 1
            reply = self.llm.chat(
                [{"role": "system", "content": system_prompt()}, *self.history],
                tools=tools.schemas(),
                tool_choice="none" if final_step else "auto",   # last step must answer
            )

            if reply.tool_calls and not final_step:
                self.history.append({
                    "role": "assistant",
                    "content": reply.content,
                    "tool_calls": [
                        {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                        for c in reply.tool_calls
                    ],
                })
                results = tools.execute_many([(c.name, c.arguments) for c in reply.tool_calls])
                for call, result in zip(reply.tool_calls, results):
                    self.history.append({"role": "tool", "tool_call_id": call.id, "content": result})
                continue

            text = clean_reply(reply.content)
            if not text:
                text = ("That one needed more thinking than I had room for. Try asking it more simply?"
                        if reply.finish_reason == "length" else "Could you rephrase that?")
            self.history.append({"role": "assistant", "content": text})
            return text

        return "I went in circles on that one. Try asking another way?"  # unreachable in practice

    def _trim_history(self):
        """Keep the last MAX_HISTORY_TURNS user turns, cutting only at a user message."""
        user_indexes = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        if len(user_indexes) > config.MAX_HISTORY_TURNS:
            del self.history[: user_indexes[-config.MAX_HISTORY_TURNS]]
