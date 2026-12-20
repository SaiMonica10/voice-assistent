"""
core/assistant.py — JARVIS as a whole: takes input from any channel, replies,
and announces things on his own.

Channels (microphone loop, web UI text box, a future phone app) only call
handle(text). Background services (reminders) call say(text). One lock keeps
turns and announcements from talking over each other.
"""

import logging
import threading

import config
from core.agent import Agent
from core.events import bus

log = logging.getLogger(__name__)

EXIT_COMMANDS = {"goodbye jarvis", "bye jarvis", "quit", "exit", "shutdown jarvis", "stop"}
CLEAR_COMMANDS = {"clear memory", "forget everything", "fresh start", "reset"}


def is_exit(text: str) -> bool:
    t = text.lower().strip(" .!")
    words = t.split()
    return t in EXIT_COMMANDS or (bool(words) and words[0] in {"goodbye", "bye", "exit", "quit"} and len(words) <= 3)


def is_clear(text: str) -> bool:
    t = text.lower()
    return any(cmd in t for cmd in CLEAR_COMMANDS)


class Assistant:
    def __init__(self, agent: Agent | None = None, voice_output: bool = config.VOICE_OUTPUT):
        self.agent = agent or Agent()
        self.voice_output = voice_output
        self.rest_status = "idle"          # the voice loop sets "listening" while it runs
        self._lock = threading.RLock()

    def handle(self, text: str) -> bool:
        """Process one user message. Returns True if the user asked to end the session."""
        text = (text or "").strip()
        if not text:
            return False

        with self._lock:
            bus.publish("message", role="user", text=text)
            log.info(f"👤 You: {text}")

            if is_exit(text):
                self.say(f"Goodbye, {config.USER_NICKNAME}. It was a pleasure serving you.")
                return True
            if is_clear(text):
                self.agent.reset()
                self.say("Memory cleared. Starting fresh.")
                return False

            bus.publish("status", status="thinking")
            self.say(self.agent.respond(text))
            return False

    def say(self, text: str):
        """Show and speak a message. Safe to call from any thread."""
        if not text:
            return
        with self._lock:
            bus.publish("status", status="speaking")
            bus.publish("message", role="jarvis", text=text)
            log.info(f"🤖 {config.JARVIS_NAME}: {text}")
            if self.voice_output:
                from voice import speaker   # imported lazily: text-only mode needs no audio libs
                speaker.speak(text)
            bus.publish("status", status=self.rest_status)

    def greet(self):
        self.say(f"Good to see you, {config.USER_NICKNAME}. All systems are online.")
        if config.BRIEFING_ON_STARTUP:
            from tools.briefing import daily_briefing
            try:
                briefing = daily_briefing(config.BRIEFING_STARTUP_SECTIONS)
            except Exception as e:
                log.warning(f"⚠️  Briefing failed: {e}", exc_info=True)
                briefing = ""
            if briefing:
                self.say(briefing)
