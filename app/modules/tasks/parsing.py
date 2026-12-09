from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from app.core import clock

from .models import KIND_EVENT, KIND_TASK, TaskDraft

_DATE_NUM_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b")
_DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_TIME_RE = re.compile(r"\b(\d{1,2})[:.](\d{2})\b")
_TIME_HOUR_RE = re.compile(r"\b(?:в|к)\s+(\d{1,2})(?:\s*(?:час|часа|часов))?\b", re.I)
_RANGE_DASH_RE = re.compile(
    r"(\d{1,2})[:.](\d{2})\s*[-–—]\s*(\d{1,2})[:.](\d{2})"
)
_RANGE_WORDS_RE = re.compile(
    r"\bс\s+(\d{1,2})(?:[:.](\d{2}))?\s+до\s+(\d{1,2})(?:[:.](\d{2}))?\b",
    re.I,
)
_DATE_TOKEN_RE = re.compile(r"\b\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?\b")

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


def parse_time_text_without_date(text: str) -> time | None:
    """Не путает дату 12.12 с временем 12:12."""
    cleaned = _DATE_TOKEN_RE.sub(" ", text or "")
    return parse_time_text(cleaned)


def parse_datetime_text(text: str, today: date | None = None) -> tuple[date | None, time | None]:
    return parse_date_text(text, today), parse_time_text(text)


def parse_time_range(text: str) -> tuple[time, time] | None:
    raw = " ".join(text.lower().split())

    match = _RANGE_DASH_RE.search(raw)
    if match:
        start_h, start_m, end_h, end_m = (int(part) for part in match.groups())
    else:
        match = _RANGE_WORDS_RE.search(raw)
        if not match:
            return None
        start_h, start_m, end_h, end_m = (
            int(match.group(1)),
            int(match.group(2) or 0),
            int(match.group(3)),
            int(match.group(4) or 0),
        )

    if not (0 <= start_h <= 23 and 0 <= end_h <= 23):
        return None
    if not (0 <= start_m <= 59 and 0 <= end_m <= 59):
        return None
    return time(start_h, start_m), time(end_h, end_m)


def normalize_category(value: object) -> str:
    raw = " ".join(str(value or "").strip().lstrip("#").split())
    return raw.lower()[:32]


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

    end_date: date | None = None
    raw_end_date = data.get("end_date")
    if raw_end_date:
        try:
            end_date = date.fromisoformat(str(raw_end_date))
        except ValueError:
            end_date = None

    end_time: time | None = None
    raw_end_time = data.get("end_time")
    if raw_end_time:
        try:
            end_time = time.fromisoformat(str(raw_end_time))
        except ValueError:
            end_time = None

    kind = str(data.get("kind") or KIND_TASK).strip().lower()
    if kind not in {KIND_TASK, KIND_EVENT}:
        kind = KIND_TASK
    if kind == KIND_EVENT:
        if due_date is None:
            kind = KIND_TASK
        elif due_time is None:
            due_time = time(9, 0)

    if kind == KIND_EVENT:
        start = datetime.combine(due_date, due_time)
        end = datetime.combine(end_date or due_date, end_time or due_time)
        if end <= start:
            end = start + timedelta(hours=1)
        end_date, end_time = end.date(), end.time()
    else:
        end_date = None
        end_time = None

    return TaskDraft(
        title=title,
        due_date=due_date,
        due_time=due_time,
        notes=notes,
        remind_before=60 if kind == KIND_EVENT else 10,
        kind=kind,
        category=normalize_category(data.get("category")),
        end_date=end_date,
        end_time=end_time,
    )
