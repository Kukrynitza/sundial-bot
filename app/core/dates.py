from __future__ import annotations

from datetime import date, datetime, time

MONTHS_RU = [
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
]

WEEKDAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def format_date_ru(value: date) -> str:
    return f"{value.day} {MONTHS_RU[value.month - 1]}"


def format_date_weekday_ru(value: date) -> str:
    return f"{format_date_ru(value)}, {WEEKDAYS_RU[value.weekday()]}"


def format_time(value: time | None) -> str:
    return value.strftime("%H:%M") if value is not None else ""


def format_due_ru(value: date, at: time | None) -> str:
    text = format_date_weekday_ru(value)
    if at is not None:
        text += f", {at:%H:%M}"
    return text


def format_dt_ru(value: datetime) -> str:
    return f"{format_date_ru(value.date())}, {value:%H:%M}"
