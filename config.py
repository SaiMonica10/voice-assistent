"""
config.py — every setting JARVIS uses, loaded once from .env at startup.

Add new settings here (read from the environment with a sensible default)
rather than hard-coding values in other modules.
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


# ─── Identity ─────────────────────────────────────────────────────────────────
JARVIS_NAME   = "JARVIS"
USER_NAME     = os.getenv("USER_NAME", "Boss")       # Full name (for logs)
USER_NICKNAME = os.getenv("USER_NICKNAME", "Boss")   # How JARVIS addresses you

# ─── LLM (OpenRouter, OpenAI-compatible API) ──────────────────────────────────
OPENROUTER_API_KEY   = os.getenv("OPENROUTER_API_KEY")   # openrouter.ai/keys
OPENROUTER_BASE_URL  = "https://openrouter.ai/api/v1"
LLM_MODEL            = os.getenv("LLM_MODEL", "nvidia/nemotron-3.5-lightning:free")
# Optional comma-separated backups OpenRouter tries if LLM_MODEL is down/limited
LLM_FALLBACK_MODELS  = _list("LLM_FALLBACK_MODELS")
LLM_TIMEOUT_SECONDS  = float(os.getenv("LLM_TIMEOUT_SECONDS", "45"))
LLM_MAX_RETRIES      = int(os.getenv("LLM_MAX_RETRIES", "2"))   # for brief rate limits / outages
LLM_MAX_TOKENS       = int(os.getenv("LLM_MAX_TOKENS", "1024")) # includes the model's reasoning
MAX_HISTORY_TURNS    = int(os.getenv("MAX_HISTORY_TURNS", "10"))  # user turns kept in context
MAX_AGENT_STEPS      = int(os.getenv("MAX_AGENT_STEPS", "5"))     # LLM calls per turn, at most

# ─── Tools ────────────────────────────────────────────────────────────────────
TOOL_TIMEOUT_SECONDS  = float(os.getenv("TOOL_TIMEOUT_SECONDS", "20"))
MAX_TOOL_OUTPUT_CHARS = int(os.getenv("MAX_TOOL_OUTPUT_CHARS", "4000"))  # saves tokens

NEWS_COUNTRY    = os.getenv("NEWS_COUNTRY", "in")  # two-letter code for headlines
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")   # openweathermap.org (weather tool is off without it)

# ─── Voice ────────────────────────────────────────────────────────────────────
VOICE_INPUT  = _bool("VOICE_INPUT", True)    # listen on this computer's microphone
VOICE_OUTPUT = _bool("VOICE_OUTPUT", True)   # speak replies with ElevenLabs

ELEVENLABS_API_KEY  = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "TX3LPaxmHKxFdv7VOQHJ")  # "Liam"
ELEVENLABS_MODEL    = os.getenv("ELEVENLABS_MODEL", "eleven_turbo_v2_5")       # low latency

LISTEN_TIMEOUT   = 10    # seconds to wait for you to start speaking
PHRASE_TIMEOUT   = 20    # max seconds for one phrase
PAUSE_THRESHOLD  = 1.5   # seconds of silence that ends a phrase (lower = snappier, may cut you off)
AMBIENT_DURATION = 0.5   # seconds to calibrate microphone noise

# ─── Web UI / server ──────────────────────────────────────────────────────────
HOST = os.getenv("HOST", "127.0.0.1")   # set 0.0.0.0 to reach JARVIS from your phone
PORT = int(os.getenv("PORT", "8000"))
# Every browser signs in once with this token (python -m core.security prints the link).
# Leave empty to have one generated into ACCESS_TOKEN_PATH.
ACCESS_TOKEN      = os.getenv("ACCESS_TOKEN", "").strip()
ACCESS_TOKEN_PATH = os.getenv("ACCESS_TOKEN_PATH", str(BASE_DIR / "data" / "access_token"))
MAX_MESSAGES_PER_MINUTE = int(os.getenv("MAX_MESSAGES_PER_MINUTE", "20"))   # per connection
# Extra web addresses allowed to open the UI, if a proxy changes the Host header
# (e.g. https://my-mac.tail1234.ts.net). Same-address access needs nothing here.
ALLOWED_ORIGINS = [o.rstrip("/").lower() for o in _list("ALLOWED_ORIGINS")]
# Sensitive actions (deleting events, opening links...) wait this long for your "yes"
CONFIRMATION_TIMEOUT_SECONDS = int(os.getenv("CONFIRMATION_TIMEOUT_SECONDS", "120"))

# ─── User preferences ─────────────────────────────────────────────────────────
DEFAULT_CITY    = os.getenv("DEFAULT_CITY", "Hyderabad")
DEFAULT_COUNTRY = os.getenv("DEFAULT_COUNTRY", "India")
TIMEZONE        = os.getenv("TIMEZONE", "Asia/Kolkata")   # zoneinfo key
BRIEFING_ON_STARTUP = _bool("BRIEFING_ON_STARTUP", False)   # true = read a briefing after the greeting
# What the startup briefing says, in order: any of weather, news, agenda
BRIEFING_STARTUP_SECTIONS = _list("BRIEFING_STARTUP_SECTIONS") or ["news"]

# ─── Google Calendar ──────────────────────────────────────────────────────────
GOOGLE_CALENDAR_ID      = os.getenv("GOOGLE_CALENDAR_ID", "primary")
GOOGLE_CREDENTIALS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
GOOGLE_TOKEN_PATH       = os.getenv("GOOGLE_TOKEN_PATH", "token.json")

REMINDER_LOOKAHEAD_MINUTES     = int(os.getenv("REMINDER_LOOKAHEAD_MINUTES", "15"))
REMINDER_POLL_INTERVAL_SECONDS = int(os.getenv("REMINDER_POLL_INTERVAL_SECONDS", "60"))

# ─── Storage & logging ────────────────────────────────────────────────────────
# Conversation history and announced reminders survive restarts in this SQLite file
DB_PATH   = os.getenv("DB_PATH", str(BASE_DIR / "data" / "jarvis.db"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")                            # DEBUG for more detail
LOG_FILE  = os.getenv("LOG_FILE", str(BASE_DIR / "logs" / "jarvis.log"))  # empty = console only


# ─── Validation ───────────────────────────────────────────────────────────────
def validate_config():
    """Stop with a clear message if a required setting is missing; warn about optional ones."""
    errors, warnings = [], []

    if not OPENROUTER_API_KEY:
        errors.append("OPENROUTER_API_KEY is missing. Get one at: https://openrouter.ai/keys")
    if VOICE_OUTPUT and not ELEVENLABS_API_KEY:
        errors.append("ELEVENLABS_API_KEY is missing (or set VOICE_OUTPUT=false for text-only replies).")
    if ACCESS_TOKEN and len(ACCESS_TOKEN) < 16:
        errors.append(
            "ACCESS_TOKEN is too short to be safe (16+ characters). Remove it to have a strong one "
            "generated, or create one with: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
        )

    if HOST not in {"127.0.0.1", "localhost", "::1"}:
        warnings.append(
            f"HOST={HOST}: JARVIS is reachable from your network over plain HTTP. Fine on your home "
            "Wi-Fi; for anywhere else use Tailscale (README: 'Using JARVIS from your phone')."
        )
    if not WEATHER_API_KEY:
        warnings.append("WEATHER_API_KEY not set — weather tool disabled. Free key: openweathermap.org")
    if not os.path.exists(GOOGLE_TOKEN_PATH):
        warnings.append(
            "Google Calendar not signed in — calendar tools and reminders disabled. "
            "Set up credentials.json (README), then run: python -m integrations.google_calendar"
        )
    if LLM_MODEL.endswith(":free"):
        warnings.append(
            "Using a free model: OpenRouter limits free requests per minute and per day. "
            "Each question uses 1-3 requests."
        )

    for w in warnings:
        log.warning(f"⚠️  Config: {w}")
    for e in errors:
        log.error(f"❌ Config error: {e}")
    if errors:
        raise SystemExit(1)
