from __future__ import annotations

import asyncio
import logging
from datetime import date

from app.core.config import settings

from .result import SearchResult

log = logging.getLogger(__name__)


async def search_all(
    from_city: str,
    to_city: str,
    on_date: date,
    sources: set[str] | None = None,
) -> SearchResult:
    """Ищет билеты на выбранных источниках параллельно.

    sources: {"atlasbus"}, {"pass_rw"} или None (оба).
    Если один источник упал, возвращает результаты второго и текст ошибки.
    """
    from .adapters.atlasbus import AtlasBusAdapter
    from .adapters.pass_rw import PassRwAdapter

    adapters = []
    if sources is None or "atlasbus" in sources:
        adapters.append(AtlasBusAdapter())
    if sources is None or "pass_rw" in sources:
        adapters.append(
            PassRwAdapter(
                proxy=settings.pass_rw_proxy or None,
                use_google_proxy=settings.pass_rw_use_google_proxy,
            )
        )
    if not adapters:
        adapters = [AtlasBusAdapter(), PassRwAdapter()]

    try:
        results = await asyncio.gather(
            *(
                asyncio.wait_for(adapter.search(from_city, to_city, on_date), timeout=45)
                for adapter in adapters
            ),
            return_exceptions=True,
        )
    finally:
        await asyncio.gather(
            *(adapter.aclose() for adapter in adapters),
            return_exceptions=True,
        )

    trips: list[Trip] = []
    errors: dict[str, str] = {}
    for adapter, result in zip(adapters, results):
        if isinstance(result, BaseException):
            log.warning("%s: %s", adapter.name, result)
            errors[adapter.name] = str(result) or type(result).__name__
        else:
            trips.extend(result)

    trips.sort(key=lambda trip: (trip.departure, trip.source))
    return SearchResult(trips=trips, errors=errors)
