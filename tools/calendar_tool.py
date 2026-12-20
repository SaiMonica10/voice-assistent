"""tools/calendar_tool.py — meetings and birthdays on Google Calendar."""

from datetime import datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

import config
from core.tools import tool
from integrations import google_calendar as gcal

_configured = gcal.is_configured


def _now() -> datetime:
    return datetime.now(ZoneInfo(config.TIMEZONE))


def _parse(value: str) -> datetime:
    dt = datetime.fromisoformat(value.strip())
    return dt.replace(tzinfo=ZoneInfo(config.TIMEZONE)) if dt.tzinfo is None else dt


def _describe(ev: dict) -> str:
    day = ev["start"].strftime("%a %d %b")
    return f"{ev['summary']} — {day}" + ("" if ev["is_all_day"] else ev["start"].strftime(", %I:%M %p"))


def _confirm_add(summary: str, start_datetime: str, end_datetime: str, description: str = "",
                 attendees: str = "") -> str:
    text = f"add '{summary}' to your calendar from {start_datetime} to {end_datetime}"
    return text + (f" and send invites to {attendees}" if attendees.strip() else "")


@tool("Add a meeting or event to the user's Google Calendar.", enabled=_configured, confirm=_confirm_add)
def add_calendar_event(
    summary: Annotated[str, "Title of the event."],
    start_datetime: Annotated[str, f"Start, ISO 8601 like '2026-07-10T15:00:00' (timezone {config.TIMEZONE})."],
    end_datetime: Annotated[str, "End, ISO 8601. If unknown, one hour after the start."],
    description: Annotated[str, "Optional details."] = "",
    attendees: Annotated[str, "Optional comma-separated attendee emails."] = "",
) -> str:
    try:
        start, end = _parse(start_datetime), _parse(end_datetime)
    except ValueError:
        return "Dates must be ISO 8601, like 2026-07-10T15:00:00."
    if end <= start:
        return "The end time must be after the start time."
    people = [a.strip() for a in attendees.split(",") if a.strip()]
    gcal.create_event(summary, start, end, description, people)
    return f"Booked: {summary}, {start.strftime('%A %d %B at %I:%M %p')}."


@tool("Remember someone's birthday as a yearly recurring calendar event.", enabled=_configured)
def add_birthday(
    person_name: Annotated[str, "Whose birthday it is."],
    month: Annotated[int, "Birth month, 1-12."],
    day: Annotated[int, "Birth day, 1-31."],
    year: Annotated[int | None, "Birth year, if known."] = None,
) -> str:
    try:
        gcal.create_birthday(person_name, month, day, year)
    except ValueError:
        return f"{month}/{day} isn't a valid date."
    return f"Saved: {person_name}'s birthday every year on {datetime(2000, month, day).strftime('%d %B')}."


@tool("List upcoming calendar events (meetings, birthdays) in the next N days.", enabled=_configured)
def list_upcoming_events(days_ahead: Annotated[int, "How many days ahead to look."] = 7) -> str:
    days_ahead = max(1, min(days_ahead, 60))
    now = _now()
    events = gcal.list_events(now, now + timedelta(days=days_ahead))
    if not events:
        return f"Nothing on the calendar in the next {days_ahead} days."
    return f"Upcoming events (next {days_ahead} days):\n" + "\n".join(_describe(ev) for ev in events)


@tool("Cancel an upcoming calendar event, matched by words in its title.", enabled=_configured,
      confirm="cancel your calendar event matching '{event_description}'")
def delete_calendar_event(event_description: Annotated[str, "Words from the event title, e.g. 'team sync'."]) -> str:
    now = _now()
    needle = event_description.lower().strip()
    matches = [ev for ev in gcal.list_events(now, now + timedelta(days=30), max_results=50)
               if needle in ev["summary"].lower()]
    if not matches:
        return f"No upcoming event matches '{event_description}'."
    if len(matches) > 1:
        return "Several events match — which one? " + "; ".join(_describe(ev) for ev in matches)
    gcal.delete_event(matches[0]["id"])
    return f"Cancelled: {_describe(matches[0])}."
