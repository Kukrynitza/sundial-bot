from __future__ import annotations

from datetime import date, datetime

from app.modules.transport.parser import parse_query

NOW = datetime(2026, 12, 7, 12, 0)


def test_arrow_format() -> None:
    query = parse_query("Минск → Гомель 20.12", now=NOW)
    assert query is not None
    assert query.from_city == "Минск"
    assert query.to_city == "Гомель"
    assert query.on_date == date(2026, 12, 20)


def test_plain_format() -> None:
    query = parse_query("Минск Гомель завтра", now=NOW)
    assert query is not None
    assert query.from_city == "Минск"
    assert query.to_city == "Гомель"
    assert query.on_date == date(2026, 12, 8)


def test_empty_and_garbage() -> None:
    assert parse_query("", now=NOW) is None
    assert parse_query("привет", now=NOW) is None
