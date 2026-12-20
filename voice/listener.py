"""voice/listener.py — speech-to-text from this computer's microphone (Google's free STT)."""

import logging

import speech_recognition as sr

import config

log = logging.getLogger(__name__)

_recognizer = sr.Recognizer()
_mic: sr.Microphone | None = None


def calibrate():
    """Open the microphone and adapt to background noise. Call once before listen()."""
    global _mic
    log.info("🎙️  Calibrating microphone...")
    _mic = sr.Microphone()
    with _mic as source:
        _recognizer.adjust_for_ambient_noise(source, duration=config.AMBIENT_DURATION)
    _recognizer.pause_threshold = config.PAUSE_THRESHOLD
    log.info("✅ Microphone ready.")


def listen() -> str | None:
    """Record one phrase and return its text, or None if nothing usable was heard."""
    if _mic is None:
        calibrate()
    try:
        with _mic as source:
            audio = _recognizer.listen(
                source, timeout=config.LISTEN_TIMEOUT, phrase_time_limit=config.PHRASE_TIMEOUT
            )
        return _recognizer.recognize_google(audio)
    except (sr.WaitTimeoutError, sr.UnknownValueError):
        return None   # silence, or speech that couldn't be understood
    except sr.RequestError as e:
        log.error(f"❌ Speech recognition service error: {e}")
        return None
