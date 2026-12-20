"""
tools/briefing.py — daily briefing: weather + top news + today's agenda.

Spoken at startup without using the LLM (saves free-tier requests), and also
available as a tool. Sources are fetched in parallel; a failing one is skipped.
The startup briefing includes only the sections in BRIEFING_STARTUP_SECTIONS
(default: news); asking JARVIS for a briefing gives all of them.
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import config
from core.tools import tool
from integrations import google_calendar
from tools.news import fetch_headlines
from tools.weather import fetch_weather

log = logging.getLogger(__name__)


def _weather() -> str:
    if not config.WEATHER_API_KEY:
        return ""
    w = fetch_weather(config.DEFAULT_CITY)
    return f"It's {w['temp_c']} degrees with {w['condition']} in {w['city']}."


def _news() -> str:
    titles = [a["title"] for a in fetch_headlines(max_articles=3) if a.get("title")]
    return ("In the news: " + ". ".join(titles) + ".") if titles else ""


def _agenda() -> str:
    if not google_calendar.is_configured():
        return ""
    start = datetime.now(ZoneInfo(config.TIMEZONE)).replace(hour=0, minute=0, second=0, microsecond=0)
    events = google_calendar.list_events(start, start + timedelta(days=1))
    if not events:
        return "Your calendar is clear today."
    return "On your agenda today: " + ", ".join(ev["summary"] for ev in events) + "."


SECTIONS = {"weather": _weather, "news": _news, "agenda": _agenda}


def daily_briefing(sections: list[str] | None = None) -> str:
    """Plain spoken sentences; empty string if every source failed.
    sections: names from SECTIONS, in the order to speak them (default: all)."""
    sources = [SECTIONS[name] for name in (sections or SECTIONS) if name in SECTIONS]
    if not sources:
        return ""
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        futures = [pool.submit(fn) for fn in sources]
    parts = []
    for fn, future in zip(sources, futures):
        try:
            if text := future.result():
                parts.append(text)
        except Exception as e:
            log.warning(f"⚠️  Briefing: {fn.__name__.strip('_')} unavailable ({e})", exc_info=True)
    return " ".join(parts)


@tool("Get the user's daily briefing: weather, top news, and today's calendar agenda.")
def get_daily_briefing() -> str:
    return daily_briefing() or "Couldn't fetch any briefing info right now."
