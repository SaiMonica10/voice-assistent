from tools import briefing


def fake_sections(monkeypatch):
    calls = []
    for name in ("weather", "news", "agenda"):
        def section(name=name):
            calls.append(name)
            return f"{name} text."
        monkeypatch.setitem(briefing.SECTIONS, name, section)
    return calls


def test_only_chosen_sections_are_fetched(monkeypatch):
    calls = fake_sections(monkeypatch)
    assert briefing.daily_briefing(["news"]) == "news text."
    assert calls == ["news"]   # weather and calendar are not even fetched


def test_default_is_everything_and_unknown_names_are_ignored(monkeypatch):
    fake_sections(monkeypatch)
    assert briefing.daily_briefing() == "weather text. news text. agenda text."
    assert briefing.daily_briefing(["agenda", "bogus"]) == "agenda text."
    assert briefing.daily_briefing(["bogus"]) == ""


def test_a_failing_section_is_skipped(monkeypatch):
    fake_sections(monkeypatch)
    monkeypatch.setitem(briefing.SECTIONS, "weather", lambda: 1 / 0)
    assert briefing.daily_briefing(["weather", "news"]) == "news text."
