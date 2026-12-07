"""
services/reminders.py — proactive reminders: JARVIS speaks up on his own about
meetings starting soon and birthdays today.

A background thread polls Google Calendar (one request per poll). Announced
events are remembered for the life of the process so nothing repeats.
Pattern for future background services: a run(assistant) function that loops
and calls assistant.say(...).
"""

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import config
from core.assistant import Assistant
from integrations import google_calendar

_announced: set[tuple[str, str]] = set()   # (event id, date)


def check_once(assistant: Assistant):
    now = datetime.now(ZoneInfo(config.TIMEZONE))
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    horizon = max(start_of_day + timedelta(days=1), now + timedelta(minutes=config.REMINDER_LOOKAHEAD_MINUTES))
    today = now.strftime("%Y-%m-%d")

    for ev in google_calendar.list_events(start_of_day, horizon, max_results=50):
        key = (ev["id"], today)
        if key in _announced:
            continue

        if ev["is_all_day"]:
            if ev["summary"].endswith("'s Birthday") and ev["start"].date() == now.date():
                assistant.say(f"Quick reminder: it's {ev['summary']} today!")
                _announced.add(key)
            continue

        minutes_away = (ev["start"] - now).total_seconds() / 60
        if 0 <= minutes_away <= config.REMINDER_LOOKAHEAD_MINUTES:
            assistant.say(f"Heads up: {ev['summary']} starts in about {max(1, round(minutes_away))} minutes.")
            _announced.add(key)


def run(assistant: Assistant):
    """Background thread entry point. Exits immediately if the calendar isn't set up."""
    if not google_calendar.is_configured():
        return
    while True:
        try:
            check_once(assistant)
        except google_calendar.CalendarNotConfigured as e:
            print(f"⚠️  Reminders paused: {e}")
            return
        except Exception as e:
            print(f"⚠️  Reminders: {e}")
        time.sleep(config.REMINDER_POLL_INTERVAL_SECONDS)
