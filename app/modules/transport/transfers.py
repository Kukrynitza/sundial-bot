from __future__ import annotations

import asyncio
import logging
import math
import time
from datetime import date, timedelta
from decimal import Decimal

from app.core.config import settings

from .models import Journey, Trip

log = logging.getLogger(__name__)

# Координаты для оценки крюка. Ключи нормализованы: нижний регистр, ё -> е.
CITY_COORDS: dict[str, tuple[float, float]] = {
    "минск": (53.9000, 27.5667),
    "гомель": (52.4345, 30.9754),
    "витебск": (55.1904, 30.2049),
    "могилев": (53.9168, 30.3449),
    "брест": (52.0976, 23.6878),
    "гродно": (53.6667, 23.8333),
    "полоцк": (55.4850, 28.7850),
    "орша": (54.5080, 30.4170),
    "барановичи": (53.1330, 26.0170),
    "бобруйск": (53.1500, 29.2330),
    "мозырь": (52.0500, 29.2670),
    "солигорск": (52.7870, 27.5410),
    "молодечно": (54.3170, 26.8500),
    "лида": (53.8830, 25.3000),
    "слуцк": (53.0270, 27.5530),
    "пинск": (52.1200, 26.1000),
    "речица": (52.3600, 30.3900),
    "светлогорск": (52.6300, 29.7300),
    "жалобин": (52.8920, 30.0240),
    "калинковичи": (52.1330, 29.3330),
}

DEFAULT_HUBS = [
    "Минск",
    "Гомель",
    "Витебск",
    "Могилёв",
    "Брест",
    "Гродно",
    "Полоцк",
    "Орша",
    "Барановичи",
    "Бобруйск",
    "Мозырь",
    "Солигорск",
    "Молодечно",
    "Лида",
    "Слуцк",
]

MAX_HUBS = 3
MAX_REQUESTS = 12
TIME_BUDGET = 45.0
MAX_WAIT = timedelta(hours=12)
MAX_TOTAL = timedelta(hours=24)


def _norm(value: str) -> str:
    return value.strip().lower().replace("ё", "е")


def haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def candidate_hubs(
    from_city: str,
    to_city: str,
    limit: int = MAX_HUBS,
) -> list[str]:
    from_key = _norm(from_city)
    to_key = _norm(to_city)
    a = CITY_COORDS.get(from_key)
    b = CITY_COORDS.get(to_key)

    if not a or not b:
        return [hub for hub in DEFAULT_HUBS if _norm(hub) not in {from_key, to_key}][:limit]

    direct = haversine(a, b)
    if direct < 1:
        return []

    scored: list[tuple[float, str]] = []
    for hub in DEFAULT_HUBS:
        key = _norm(hub)
        if key in {from_key, to_key}:
            continue
        point = CITY_COORDS.get(key)
        if not point:
            continue
        detour = (haversine(a, point) + haversine(point, b)) / direct
        if detour <= 1.8:
            scored.append((detour, hub))

    if not scored:
        return [hub for hub in DEFAULT_HUBS if _norm(hub) not in {from_key, to_key}][:limit]

    scored.sort(key=lambda item: (item[0], item[1]))
    return [hub for _, hub in scored[:limit]]


class SearchService:
    """Переиспользует адаптеры между участками, чтобы работали throttle и кэш."""

    def __init__(self, sources: set[str] | None = None) -> None:
        from .adapters.atlasbus import AtlasBusAdapter
        from .adapters.pass_rw import PassRwAdapter

        self.sources = sources or {"atlasbus", "pass_rw"}
        self.atlas = AtlasBusAdapter() if "atlasbus" in self.sources else None
        self.pass_rw = (
            PassRwAdapter(
                proxy=settings.pass_rw_proxy or None,
                use_google_proxy=settings.pass_rw_use_google_proxy,
            )
            if "pass_rw" in self.sources
            else None
        )
        self.sources = {
            name
            for name, adapter in (("atlasbus", self.atlas), ("pass_rw", self.pass_rw))
            if adapter is not None
        }

    async def aclose(self) -> None:
        tasks = []
        if self.atlas is not None:
            tasks.append(self.atlas.aclose())
        if self.pass_rw is not None:
            tasks.append(self.pass_rw.aclose())
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def search(self, from_city: str, to_city: str, on_date: date) -> list[Trip]:
        tasks = []
        names = []
        if self.atlas is not None:
            tasks.append(self.atlas.search(from_city, to_city, on_date))
            names.append("atlasbus")
        if self.pass_rw is not None:
            tasks.append(self.pass_rw.search(from_city, to_city, on_date))
            names.append("pass_rw")

        results = await asyncio.gather(*tasks, return_exceptions=True)
        trips: list[Trip] = []
        for name, result in zip(names, results):
            if isinstance(result, BaseException):
                log.warning("transfer leg %s -> %s (%s): %s", from_city, to_city, name, result)
                continue
            trips.extend(result)
        trips.sort(key=lambda trip: trip.departure)
        return trips


def _buffer_minutes(first: Trip, second: Trip) -> int:
    if first.transport == "bus" and second.transport == "bus":
        return 30
    if first.transport == "train" and second.transport == "train":
        return 45
    return 60


def _total_price(legs: list[Trip]) -> tuple[Decimal | None, str | None]:
    prices = [leg.min_price for leg in legs]
    currencies = {leg.currency for leg in legs if leg.currency}
    if all(price is not None for price in prices) and len(currencies) == 1:
        return sum(prices, Decimal("0")), next(iter(currencies))
    return None, None


def _min_seats(legs: list[Trip]) -> int | None:
    known = [leg.total_seats for leg in legs if leg.total_seats is not None]
    return min(known) if known else None


def build_journeys(
    first_legs: list[Trip],
    second_legs: list[Trip],
    hub: str,
) -> list[Journey]:
    journeys: list[Journey] = []
    for first in first_legs:
        for second in second_legs:
            buffer = _buffer_minutes(first, second)
            earliest_departure = first.arrival + timedelta(minutes=buffer)
            if second.departure < earliest_departure:
                continue

            wait = second.departure - first.arrival
            if wait > MAX_WAIT:
                continue

            total = second.arrival - first.departure
            if total <= timedelta(0) or total > MAX_TOTAL:
                continue

            price, currency = _total_price([first, second])
            journeys.append(
                Journey(
                    legs=[first, second],
                    transfer_cities=[hub],
                    total_duration=total,
                    total_price=price,
                    currency=currency,
                    min_seats=_min_seats([first, second]),
                )
            )
    return journeys


def rank_journeys(journeys: list[Journey]) -> list[Journey]:
    unique: dict[tuple[str, ...], Journey] = {}
    for journey in journeys:
        key = tuple(leg.trip_key for leg in journey.legs)
        existing = unique.get(key)
        if existing is None or journey.total_duration < existing.total_duration:
            unique[key] = journey

    return sorted(
        unique.values(),
        key=lambda journey: (
            journey.total_duration,
            journey.transfers,
            journey.total_price if journey.total_price is not None else Decimal("999999"),
        ),
    )[:3]


async def search_one_transfer(
    from_city: str,
    to_city: str,
    on_date: date,
    sources: set[str] | None = None,
) -> list[Journey]:
    hubs = candidate_hubs(from_city, to_city)
    if not hubs:
        return []

    service = SearchService(sources)
    deadline = time.monotonic() + TIME_BUDGET
    requests = 0
    journeys: list[Journey] = []

    try:
        for hub in hubs:
            if requests >= MAX_REQUESTS or time.monotonic() >= deadline:
                break

            try:
                first_legs = await asyncio.wait_for(
                    service.search(from_city, hub, on_date),
                    timeout=20,
                )
            except asyncio.TimeoutError:
                log.warning("transfer: таймаут %s -> %s", from_city, hub)
                continue
            requests += len(service.sources)
            if not first_legs:
                continue

            try:
                second_legs = await asyncio.wait_for(
                    service.search(hub, to_city, on_date),
                    timeout=20,
                )
            except asyncio.TimeoutError:
                log.warning("transfer: таймаут %s -> %s", hub, to_city)
                continue
            requests += len(service.sources)
            if not second_legs:
                continue

            journeys.extend(build_journeys(first_legs, second_legs, hub))
            await asyncio.sleep(1)
    finally:
        await service.aclose()

    return rank_journeys(journeys)
