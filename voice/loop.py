"""voice/loop.py — the microphone channel: listen → assistant.handle → repeat."""

import logging

from core.assistant import Assistant
from core.events import bus
from voice import listener

log = logging.getLogger(__name__)

MAX_SILENT_ATTEMPTS = 3


def run(assistant: Assistant):
    listener.calibrate()
    assistant.rest_status = "listening"
    bus.publish("status", status="listening")
    misses = 0

    while True:
        text = listener.listen()
        if not text:
            misses += 1
            if misses >= MAX_SILENT_ATTEMPTS:
                log.info("👂 Still listening...")
                misses = 0
            continue
        misses = 0
        if assistant.handle(text):
            break

    assistant.rest_status = "idle"
    bus.publish("status", status="idle")
    log.info("🎙️  Voice input stopped (the web UI still works).")
