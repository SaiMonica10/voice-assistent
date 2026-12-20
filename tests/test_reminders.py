from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import config
from core import store
from services import reminders

TZ = ZoneInfo(config.TIMEZONE)
NOW = datetime(2026, 12, 20, 10, 0, tzinfo=TZ)


class FakeAssistant:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(config, "REMINDER_LOOKAHEAD_MINUTES", 15)

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(reminders, "datetime", FrozenDatetime)
    events = []
    monkeypatch.setattr(reminders.google_calendar, "list_events", lambda *a, **k: events)
    return events, FakeAssistant()


def event(id, summary, start, all_day=False):
    return {"id": id, "summary": summary, "start": start, "is_all_day": all_day}


def test_announces_soon_meetings_once(setup):
    events, assistant = setup
    events += [
        event("m1", "Standup", NOW + timedelta(minutes=10)),
        event("m2", "Lunch", NOW + timedelta(hours=2)),        # too far away
        event("m3", "Earlier", NOW - timedelta(minutes=5)),    # already started
    ]

    reminders.check_once(assistant)
    reminders.check_once(assistant)

    assert assistant.said == ["Heads up: Standup starts in about 10 minutes."]


def test_announces_birthdays_today_only(setup):
    events, assistant = setup
    midnight = NOW.replace(hour=0)
    events += [
        event("b1", "Asha's Birthday", midnight, all_day=True),
        event("h1", "Public Holiday", midnight, all_day=True),
    ]

    reminders.check_once(assistant)
    reminders.check_once(assistant)

    assert assistant.said == ["Quick reminder: it's Asha's Birthday today!"]


def test_announcements_survive_a_restart(setup, monkeypatch, tmp_path):
    events, before_restart = setup
    events.append(event("m1", "Standup", NOW + timedelta(minutes=10)))
    db = str(tmp_path / "jarvis.db")

    monkeypatch.setattr(store, "_store", store.Store(db))
    reminders.check_once(before_restart)
    store._store.close()

    monkeypatch.setattr(store, "_store", store.Store(db))   # a new process, same file
    after_restart = FakeAssistant()
    reminders.check_once(after_restart)
    store._store.close()

    assert len(before_restart.said) == 1
    assert after_restart.said == []


def test_run_exits_when_calendar_not_configured(monkeypatch):
    monkeypatch.setattr(reminders.google_calendar, "is_configured", lambda: False)
    reminders.run(FakeAssistant())   # returns instead of looping forever
