from __future__ import annotations

from datetime import date, time

from app.modules.tasks.parsing import (
    draft_from_json,
    parse_date_text,
    parse_time_text,
)


def test_parse_relative_dates() -> None:
    today = date(2026, 12, 8)
    assert parse_date_text("сегодня", today) == today
    assert parse_date_text("завтра в 15:00", today) == date(2026, 12, 9)
    assert parse_date_text("послезавтра", today) == date(2026, 12, 10)


def test_parse_numeric_and_iso_dates() -> None:
    today = date(2026, 12, 8)
    assert parse_date_text("20.12", today) == date(2026, 12, 20)
    assert parse_date_text("2026-12-09", today) == date(2026, 12, 9)


def test_parse_weekday() -> None:
    # 8 декабря 2026 — вторник.
    today = date(2026, 12, 8)
    assert parse_date_text("в пятницу", today) == date(2026, 12, 11)


def test_parse_time() -> None:
    assert parse_time_text("15:30") == time(15, 30)
    assert parse_time_text("в 15") == time(15, 0)
    assert parse_time_text("в 7 вечера") == time(19, 0)
    assert parse_time_text("без времени") is None


def test_draft_from_json() -> None:
    draft = draft_from_json(
        {
            "title": "Созвон с врачом",
            "date": "2026-12-09",
            "time": "15:00",
            "notes": "взять анализы",
        }
    )
    assert draft.title == "Созвон с врачом"
    assert draft.due_date == date(2026, 12, 9)
    assert draft.due_time == time(15, 0)
    assert draft.notes == "взять анализы"


def test_draft_from_bad_json_values() -> None:
    draft = draft_from_json({"title": "", "date": "bad", "time": "bad"})
    assert draft.title == "Задача"
    assert draft.due_date is None
    assert draft.due_time is None
