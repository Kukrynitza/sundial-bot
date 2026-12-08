from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from app.core import clock


@dataclass(slots=True)
class Query:
    from_city: str
    to_city: str
    on_date: date


_NUM_DATE_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")


_STOP_WORDS = {
    "из",
    "от",
    "до",
    "в",
    "во",
    "на",
    "билет",
    "билеты",
    "поезд",
    "поезда",
    "автобус",
    "автобусы",
    "маршрут",
    "маршруты",
    "пожалуйста",
}

_ARROW_RE = re.compile(r"\s*(?:→|->|—|–|=>)\s*")


def parse_query(text: str, now: datetime | None = None) -> Query | None:
    """Разбирает «Минск Гомель 20.12» или «Минск → Гомель завтра».

    Если дата не найдена — используется сегодня. Если города не удалось
    выделить однозначно — возвращает None, и бот просит формат с «→».
    """
    raw = " ".join(text.split())
    if not raw:
        return None

    now = now or clock.now()
    on_date = now.date()

    from dateparser.search import search_dates

    found = search_dates(
        raw,
        languages=["ru"],
        settings={
            "PREFER_DATES_FROM": "future",
            "DATE_ORDER": "DMY",
            "RELATIVE_BASE": now,
            "RETURN_AS_TIMEZONE_AWARE": False,
        },
    )
    date_found = False
    if found:
        for substring, parsed in found:
            if parsed is None:
                continue
            on_date = parsed.date()
            raw = raw.replace(substring, " ")
            date_found = True
            break

    if not date_found:
        numeric_date, matched = _extract_numeric_date(raw, now)
        if numeric_date is not None and matched:
            on_date = numeric_date
            raw = raw.replace(matched, " ", 1)
    raw = raw.replace(",", " ").strip()

    if _ARROW_RE.search(raw):
        parts = _ARROW_RE.split(raw, maxsplit=1)
    else:
        words = [
            word
            for word in re.split(r"\s+", raw)
            if word and word.lower().strip(".,!?") not in _STOP_WORDS
        ]
        if len(words) != 2:
            return None
        parts = words

    if len(parts) != 2:
        return None

    from_city = parts[0].strip(" .,!?-\t")
    to_city = parts[1].strip(" .,!?-\t")
    if not from_city or not to_city:
        return None

    return Query(from_city=from_city, to_city=to_city, on_date=on_date)


def _extract_numeric_date(text: str, now: datetime) -> tuple[date | None, str | None]:
    match = _ISO_DATE_RE.search(text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        try:
            return date(year, month, day), match.group(0)
        except ValueError:
            pass

    match = _NUM_DATE_RE.search(text)
    if not match:
        return None, None

    day, month = int(match.group(1)), int(match.group(2))
    year_text = match.group(3)
    year = int(year_text) if year_text else now.year
    if year < 100:
        year += 2000

    try:
        candidate = date(year, month, day)
    except ValueError:
        return None, None

    if not year_text and candidate < now.date():
        try:
            candidate = date(year + 1, month, day)
        except ValueError:
            return None, None

    return candidate, match.group(0)


def query_help() -> str:
    return (
        "🚆 <b>Транспорт</b>\n\n"
        "Кнопка <b>«🏠 Меню»</b> внизу — главное меню, оттуда можно перейти "
        "в любой раздел.\n\n"
        "<b>Поиск по кнопкам:</b>\n"
        "1. Город отправления.\n"
        "2. Город прибытия.\n"
        "3. Дата в календаре.\n"
        "4. Транспорт: поезда, автобусы или всё.\n\n"
        "<b>Команды:</b>\n"
        "• /transport — меню транспорта\n"
        "• /transport_bus Минск Гомель 20.12 — только автобусы\n"
        "• /transport_train Минск Гомель 20.12 — только поезда\n"
        "• /transport_search — поиск по кнопкам\n"
        "• /transport_watches — наблюдения\n"
        "• /transport_stop — остановить все наблюдения\n\n"
        "Можно и текстом:\n"
        "• <code>Минск → Витебск 20.12</code>\n"
        "• <code>Минск Витебск завтра</code>\n"
        "• <code>Витебск → Могилёв 2026-12-09</code>\n\n"
        "🔔 <b>Наблюдения</b>\n"
        "Нажми «🔔 Наблюдения» внизу или в меню. "
        "Нажми на наблюдение, чтобы остановить его.\n\n"
        "🎫 <b>Покупка</b>\n"
        "Внизу результатов — ссылка на поиск AtlasBus по этому маршруту и дате.\n"
        "Для БЧ, если сайт недоступен, будет fallback-ссылка."
    )
