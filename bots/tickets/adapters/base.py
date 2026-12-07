from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable

from ..models import Trip


class SourceUnavailable(RuntimeError):
    """Источник временно недоступен: блокировка, таймаут, 5xx."""


@runtime_checkable
class Adapter(Protocol):
    name: str

    async def search(self, from_city: str, to_city: str, on_date: date) -> list[Trip]:
        ...

    async def aclose(self) -> None:
        ...
