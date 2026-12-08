from __future__ import annotations

import re
from datetime import date, time, timedelta

from app.core import clock

from .models import TaskDraft

_DATE_NUM_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b")
_DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_TIME_RE = re.compile(r"\b(\d{1,2})[:.](\d{2})\b")
_TIME_HOUR_RE = re.compile(r"\b(?:в|к)\s+(\d{1,2})(?:\s*(?:час|часа|часов))?\b", re.I)

_WEEKDAYS = {
    "понедельник": 0,
    "вторник": 1,
    "среда": 2,
    "среду": 2,
    "четверг": 3,
    "пятница": 4,
    "пятницу": 4,
    "суббота": 5,
    "субботу": 5,
    "воскресенье": 6,
}


def parse_date_text(text: str, today: date | None = None) -> date | None:
    raw = " ".join(text.lower().split())
    today = today or clock.today()

    if "послезавтра" in raw:
        return today + timedelta(days=2)
    if "завтра" in raw:
        return today + timedelta(days=1)
    if "сегодня" in raw:
        return today

    match = _DATE_ISO_RE.search(raw)
    if match:
        year, month, day = (int(part) for part in match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            return None

    match = _DATE_NUM_RE.search(raw)
    if match:
        day, month = int(match.group(1)), int(match.group(2))
        year_text = match.group(3)
        year = int(year_text) if year_text else today.year
        if year < 100:
            year += 2000
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None
        if not year_text and candidate < today:
            try:
                candidate = date(year + 1, month, day)
            except ValueError:
                return None
        return candidate

    for name, weekday in _WEEKDAYS.items():
        if name in raw:
            delta = (weekday - today.weekday()) % 7
            if delta == 0:
                delta = 7
            return today + timedelta(days=delta)

    match = re.search(r"через\s+(\d{1,2})\s+д", raw)
    if match:
        return today + timedelta(days=int(match.group(1)))

    return None


def parse_time_text(text: str) -> time | None:
    raw = " ".join(text.lower().split())

    match = _TIME_RE.search(raw)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if hour == 24 and minute == 0:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return time(hour, minute)

    match = _TIME_HOUR_RE.search(raw)
    if match:
        hour = int(match.group(1))
        if "вечера" in raw and hour < 12:
            hour += 12
        if "утра" in raw and hour == 12:
            hour = 0
        if 0 <= hour <= 23:
            return time(hour, 0)

    if "полдень" in raw:
        return time(12, 0)
    if "полночь" in raw:
        return time(0, 0)

    return None


def parse_datetime_text(text: str, today: date | None = None) -> tuple[date | None, time | None]:
    return parse_date_text(text, today), parse_time_text(text)


def draft_from_json(data: dict, fallback_title: str = "") -> TaskDraft:
    title = str(data.get("title") or fallback_title or "Задача").strip()
    notes = str(data.get("notes") or "").strip()

    due_date: date | None = None
    raw_date = data.get("date")
    if raw_date:
        try:
            due_date = date.fromisoformat(str(raw_date))
        except ValueError:
            due_date = None

    due_time: time | None = None
    raw_time = data.get("time")
    if raw_time:
        try:
            due_time = time.fromisoformat(str(raw_time))
        except ValueError:
            due_time = None

    return TaskDraft(title=title, due_date=due_date, due_time=due_time, notes=notes)
