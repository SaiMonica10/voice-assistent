"""
core/agent.py — the reasoning loop (ReAct: reason → call tools → observe → answer).

One call to respond() is one conversation turn:
  1. send the conversation + available tools to the LLM
  2. if it asks for tools, run them (in parallel) and send the results back
  3. repeat until it answers in plain text (at most MAX_AGENT_STEPS LLM calls)

If the LLM fails mid-turn (or anything else goes wrong), the turn is rolled
back so the saved history never contains half a tool exchange (which would
break every later request).

History is saved to the store after every completed turn, so JARVIS picks up
the conversation where it left off after a restart.

Guardrail: tools registered with confirm=... never run on the model's say-so.
The agent asks the user, and only the user's next message, if it is a plain
"yes", runs the action (within CONFIRMATION_TIMEOUT_SECONDS). The model can't
answer for the user, and neither can text inside a web page or search result.
"""

import logging
import re
import time
from dataclasses import dataclass, field

import config
import tools as tool_plugins
from core import tools
from core.llm import LLMClient, LLMError
from core.prompt import system_prompt
from core.store import Store, get_store
from core.text import clean_reply

log = logging.getLogger(__name__)

_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "do it", "go ahead",
        "yes please", "yes go ahead", "yes do it", "please do", "go for it"}
_NO = {"no", "nope", "nah", "cancel", "dont", "do not", "no thanks", "never mind", "nevermind", "abort"}


def confirmation_answer(text: str) -> str | None:
    """'yes' or 'no' only for a plain answer; anything else (e.g. 'yes but at 5pm') is None."""
    words = re.sub(r"[^a-z]+", " ", text.lower().replace("'", "")).split()
    words = [w for w in words if w != "jarvis"]   # "yes, JARVIS" counts as "yes"
    t = " ".join(words)
    if t in _YES:
        return "yes"
    if t in _NO:
        return "no"
    return None


@dataclass
class PendingAction:
    calls: list[tuple[str, str, str]]           # (tool name, arguments JSON, what the user was asked)
    created: float = field(default_factory=time.monotonic)

    def expired(self) -> bool:
        return time.monotonic() - self.created > config.CONFIRMATION_TIMEOUT_SECONDS


class Agent:
    def __init__(self, llm: LLMClient | None = None, store: Store | None = None):
        tool_plugins.load_all()
        self.llm = llm or LLMClient()
        self.store = store or get_store()
        # user / assistant / tool messages (no system prompt)
        self.history: list[dict] = self.store.load_history()
        self.pending: PendingAction | None = None   # waiting for the user's yes/no (never saved)
        names = ", ".join(t.name for t in tools.available()) or "none"
        log.info(f"✅ {config.JARVIS_NAME} brain online: {self.llm.model} via OpenRouter")
        log.info(f"   Tools: {names}")
        if self.history:
            turns = sum(m["role"] == "user" for m in self.history)
            log.info(f"   Restored {turns} earlier turn(s) of conversation")

    def respond(self, user_text: str) -> str:
        pending, self.pending = self.pending, None
        if pending and not pending.expired():
            answer = confirmation_answer(user_text)
            if answer == "yes":
                return self._finish_turn(user_text, self._run_confirmed(pending))
            if answer == "no":
                log.info("🛑 User declined: " + "; ".join(prompt for _, _, prompt in pending.calls))
                return self._finish_turn(user_text, "Okay, I won't.")
            # Anything else: the action is dropped and the message is handled normally

        turn_start = len(self.history)
        self.history.append({"role": "user", "content": user_text})
        try:
            reply = self._run_turn()
        except LLMError as e:
            log.error(f"❌ LLM error ({type(e).__name__}): {str(e)[:200]}")
            del self.history[turn_start:]
            return e.user_message
        except Exception:
            log.exception("❌ Unexpected error during a turn")
            del self.history[turn_start:]
            return "Something broke on my end. Try that again?"
        self._trim_history()
        self._save()
        return reply

    def reset(self):
        self.history.clear()
        self.pending = None
        self._save()
        log.info("🧹 Conversation history cleared.")

    def _save(self):
        try:
            self.store.save_history(self.history)
        except Exception:
            # Losing the saved copy is better than losing the conversation
            log.exception("⚠️  Couldn't save conversation history")

    # ─── Internals ────────────────────────────────────────────────────────────
    def _finish_turn(self, user_text: str, reply: str) -> str:
        self.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        self._trim_history()
        self._save()
        return reply

    def _run_confirmed(self, pending: PendingAction) -> str:
        log.info("✅ User confirmed: " + "; ".join(prompt for _, _, prompt in pending.calls))
        results = tools.execute_many([(name, args) for name, args, _ in pending.calls])
        return clean_reply(" ".join(results)) or "Done."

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
                prompts = {c.id: tools.confirmation_prompt(c.name, c.arguments) for c in reply.tool_calls}
                allowed = [c for c in reply.tool_calls if not prompts[c.id]]
                results = dict(zip(
                    (c.id for c in allowed),
                    tools.execute_many([(c.name, c.arguments) for c in allowed]),
                ))
                for call in reply.tool_calls:
                    content = results.get(call.id, "Not done: waiting for the user to confirm.")
                    self.history.append({"role": "tool", "tool_call_id": call.id, "content": content})

                held = [c for c in reply.tool_calls if prompts[c.id]]
                if held:
                    # Stop here and ask; only the user's own "yes" next turn runs these
                    self.pending = PendingAction([(c.name, c.arguments, prompts[c.id]) for c in held])
                    question = f"Just to confirm: shall I {' and '.join(prompts[c.id] for c in held)}? Yes or no?"
                    self.history.append({"role": "assistant", "content": question})
                    return question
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
