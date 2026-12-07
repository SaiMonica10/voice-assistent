"""
integrations/google_calendar.py — Google Calendar OAuth + event CRUD.

One-time setup (see README "Google Calendar Setup"): put an OAuth "Desktop
app" client in credentials.json, then sign in once:

    python -m integrations.google_calendar

That saves token.json, which is refreshed silently after that. Run the same
command again if Google ever reports the login expired.

Google's libraries are slow to import, so they load on first use, not at
startup. The API client isn't thread-safe; the reminder thread and tool calls
share it, so every request goes through one lock.
"""

import os
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import config

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]

_service = None
_lock = threading.RLock()


class CalendarNotConfigured(Exception):
    pass


SIGN_IN_HINT = "Run 'python -m integrations.google_calendar' to sign in to Google Calendar."


def is_configured() -> bool:
    """True once signed in (token.json exists). The login may still have expired."""
    return os.path.exists(config.GOOGLE_TOKEN_PATH)


def _get_service():
    global _service
    if _service is not None:
        return _service

    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    if not os.path.exists(config.GOOGLE_TOKEN_PATH):
        raise CalendarNotConfigured(f"Not signed in to Google Calendar. {SIGN_IN_HINT}")
    creds = Credentials.from_authorized_user_file(config.GOOGLE_TOKEN_PATH, SCOPES)

    if not creds.valid:
        if not creds.refresh_token:
            raise CalendarNotConfigured(f"Google Calendar login is incomplete. {SIGN_IN_HINT}")
        try:
            creds.refresh(Request())
        except RefreshError:
            raise CalendarNotConfigured(f"Google Calendar login expired. {SIGN_IN_HINT}")
        _save(creds)

    _service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    return _service


def _save(creds):
    with open(config.GOOGLE_TOKEN_PATH, "w") as token_file:
        token_file.write(creds.to_json())


def sign_in():
    """Interactive Google sign-in (opens a browser). Saves token.json."""
    global _service
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not os.path.exists(config.GOOGLE_CREDENTIALS_PATH):
        raise SystemExit(f"{config.GOOGLE_CREDENTIALS_PATH} not found. See README 'Google Calendar Setup'.")
    flow = InstalledAppFlow.from_client_secrets_file(config.GOOGLE_CREDENTIALS_PATH, SCOPES)
    _save(flow.run_local_server(port=0))
    with _lock:
        _service = None


def _tz() -> ZoneInfo:
    return ZoneInfo(config.TIMEZONE)


def list_events(time_min: datetime, time_max: datetime, max_results: int = 20) -> list[dict]:
    """Events in [time_min, time_max) as {id, summary, start (datetime), is_all_day}."""
    with _lock:
        response = _get_service().events().list(
            calendarId=config.GOOGLE_CALENDAR_ID,
            timeMin=time_min.isoformat(),
            timeMax=time_max.isoformat(),
            maxResults=max_results,
            singleEvents=True,
            orderBy="startTime",
        ).execute()

    events = []
    for item in response.get("items", []):
        start = item["start"]
        is_all_day = "date" in start
        start_dt = (
            datetime.fromisoformat(start["date"]).replace(tzinfo=_tz())
            if is_all_day else datetime.fromisoformat(start["dateTime"]).astimezone(_tz())
        )
        events.append({
            "id": item["id"],
            "summary": item.get("summary", "(no title)"),
            "start": start_dt,
            "is_all_day": is_all_day,
        })
    return events


def create_event(summary: str, start: datetime, end: datetime,
                 description: str = "", attendees: list[str] | None = None) -> dict:
    body = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": start.isoformat(), "timeZone": config.TIMEZONE},
        "end": {"dateTime": end.isoformat(), "timeZone": config.TIMEZONE},
    }
    if attendees:
        body["attendees"] = [{"email": email} for email in attendees]

    with _lock:
        events = _get_service().events()
        try:
            return events.insert(calendarId=config.GOOGLE_CALENDAR_ID, body=body).execute()
        except Exception:
            if not attendees:
                raise
            # Personal tokens may not be allowed to invite people: create it without invites.
            body.pop("attendees")
            return events.insert(calendarId=config.GOOGLE_CALENDAR_ID, body=body).execute()


def create_birthday(person_name: str, month: int, day: int, year: int | None = None) -> dict:
    """All-day event repeating yearly. Without a year, starts this year."""
    start = datetime(year or datetime.now(_tz()).year, month, day)
    body = {
        "summary": f"{person_name}'s Birthday",
        "start": {"date": start.strftime("%Y-%m-%d")},
        "end": {"date": (start + timedelta(days=1)).strftime("%Y-%m-%d")},
        "recurrence": ["RRULE:FREQ=YEARLY"],
    }
    with _lock:
        return _get_service().events().insert(calendarId=config.GOOGLE_CALENDAR_ID, body=body).execute()


def delete_event(event_id: str):
    """Delete by id. An event that's already gone counts as deleted."""
    with _lock:
        try:
            _get_service().events().delete(calendarId=config.GOOGLE_CALENDAR_ID, eventId=event_id).execute()
        except Exception as e:
            if "404" not in str(e) and "410" not in str(e):
                raise


if __name__ == "__main__":
    sign_in()
    upcoming = list_events(datetime.now(_tz()), datetime.now(_tz()) + timedelta(days=7))
    print(f"✅ Signed in to Google Calendar. {len(upcoming)} event(s) in the next 7 days.")
