from __future__ import annotations

from datetime import date, datetime

from app.core import clock


def test_today_returns_date() -> None:
    assert isinstance(clock.today(), date)


def test_now_is_naive_minsk_time() -> None:
    value = clock.now()
    assert isinstance(value, datetime)
    assert value.tzinfo is None
