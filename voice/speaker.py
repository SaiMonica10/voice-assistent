"""voice/speaker.py — text-to-speech with ElevenLabs, played on this computer."""

import io
import threading

import config

_client = None
_lock = threading.Lock()   # one voice at a time (pygame has a single music channel)


def _init():
    global _client
    if _client is None:
        import pygame
        from elevenlabs.client import ElevenLabs
        pygame.mixer.init()
        _client = ElevenLabs(api_key=config.ELEVENLABS_API_KEY)
    return _client


def speak(text: str):
    """Speak text aloud and block until finished. Never raises: on failure the text is still shown."""
    if not text or not text.strip():
        return
    with _lock:
        try:
            import pygame
            client = _init()
            audio = b"".join(client.text_to_speech.convert(
                text=text,
                voice_id=config.ELEVENLABS_VOICE_ID,
                model_id=config.ELEVENLABS_MODEL,
                output_format="mp3_44100_128",
            ))
            pygame.mixer.music.load(io.BytesIO(audio), "mp3")
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                pygame.time.wait(50)
        except Exception as e:
            print(f"⚠️  TTS error: {e}")
