from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

MINSK = ZoneInfo("Europe/Minsk")


def now() -> datetime:
    """Наивное локальное время Минска — как departure/arrival в данных сайтов."""
    return datetime.now(MINSK).replace(tzinfo=None)


def today() -> date:
    return now().date()
