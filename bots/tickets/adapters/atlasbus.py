from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx

from ..models import SeatOption, Trip
from .base import SourceUnavailable

log = logging.getLogger(__name__)

BASE = "https://atlasbus.by"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
API_HEADERS = {
    "Accept": "application/json",
    "x-project-identifier": "morda",
    "x-application-source": "web",
}


class AtlasBusAdapter:
    name = "atlasbus"

    def __init__(self, timeout: float = 20.0) -> None:
        self._client = httpx.AsyncClient(
            base_url=BASE,
            timeout=timeout,
            follow_redirects=True,
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
                "Referer": BASE + "/",
                "Origin": BASE,
            },
        )
        self._city_cache: dict[str, dict[str, Any] | None] = {}
        self._sem = asyncio.Semaphore(4)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get_json(
        self,
        path: str,
        params: dict[str, Any],
        attempts: int = 3,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(attempts):
            try:
                async with self._sem:
                    response = await self._client.get(path, params=params, headers=API_HEADERS)
                if response.status_code in {429, 500, 502, 503, 504}:
                    last_error = SourceUnavailable(f"atlasbus: HTTP {response.status_code}")
                    if attempt < attempts - 1:
                        await asyncio.sleep(0.6 * (2**attempt))
                    continue
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt < attempts - 1:
                    await asyncio.sleep(0.6 * (2**attempt))
        raise SourceUnavailable(f"atlasbus: {last_error}")

    async def resolve_city(self, name: str) -> dict[str, Any] | None:
        key = _norm(name)
        if key in self._city_cache:
            return self._city_cache[key]

        data = await self._get_json(
            "/api/search/suggest",
            {"user_input": name, "locale": "ru"},
        )
        if not isinstance(data, list):
            self._city_cache[key] = None
            return None

        best: dict[str, Any] | None = None
        for item in data:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            if _norm(str(item.get("name", ""))) == key:
                if item.get("country") == "BY":
                    best = item
                    break
                if best is None:
                    best = item
        if best is None:
            best = next(
                (item for item in data if isinstance(item, dict) and item.get("id")),
                None,
            )
        self._city_cache[key] = best
        return best

    async def search(self, from_city: str, to_city: str, on_date: date) -> list[Trip]:
        from_item, to_item = await asyncio.gather(
            self.resolve_city(from_city),
            self.resolve_city(to_city),
        )
        if not from_item or not to_item:
            log.warning("atlasbus: не удалось определить город: %s -> %s", from_city, to_city)
            return []

        data = await self._get_json(
            "/api/search",
            {
                "from_id": from_item["id"],
                "to_id": to_item["id"],
                "date": on_date.isoformat(),
                "passengers": 1,
            },
        )
        rides = data.get("rides", []) if isinstance(data, dict) else []
        trips: list[Trip] = []
        for ride in rides:
            if not isinstance(ride, dict):
                continue
            trip = self._to_trip(ride, from_city, to_city)
            if trip is not None:
                trips.append(trip)
        return trips

    def _to_trip(self, ride: dict[str, Any], from_city: str, to_city: str) -> Trip | None:
        try:
            departure = datetime.fromisoformat(str(ride["departure"]))
            arrival = datetime.fromisoformat(str(ride["arrival"]))
        except (KeyError, ValueError):
            return None

        if arrival <= departure:
            arrival += timedelta(days=1)

        price = _decimal(ride.get("price"))
        seats = _int(ride.get("freeSeats"))
        currency = ride.get("currency") if isinstance(ride.get("currency"), str) else None
        carrier = ride.get("carrier") if isinstance(ride.get("carrier"), str) else None

        bus = ride.get("bus") or {}
        bus_label = " ".join(
            str(part) for part in (bus.get("mark"), bus.get("model")) if part
        )
        trip_number = str(ride.get("name") or bus_label or "").strip() or None

        ride_id = str(ride.get("id") or "")
        trip_key = hashlib.sha1(
            f"atlasbus|{ride_id}|{departure.isoformat()}".encode("utf-8")
        ).hexdigest()[:16]
        buy_url = (
            f"{BASE}/booking/{quote(ride_id, safe='')}"
            if ride_id
            else f"{BASE}/"
        )

        return Trip(
            source="atlasbus",
            transport="bus",
            from_city=from_city,
            to_city=to_city,
            departure=departure,
            arrival=arrival,
            duration=arrival - departure,
            carrier=carrier,
            options=[
                SeatOption(
                    label="Автобус",
                    seats=seats,
                    price=price,
                    currency=currency,
                )
            ],
            buy_url=buy_url,
            trip_key=trip_key,
            trip_number=trip_number,
            raw=ride,
        )


def _norm(value: str) -> str:
    return value.strip().lower().replace("ё", "е")


def search_url(from_city: str, to_city: str, on_date: date) -> str:
    """Ссылка на страницу поиска AtlasBus для выбранного маршрута и даты."""
    prefix = quote("Маршруты", safe="")
    return (
        f"{BASE}/{prefix}/{quote(from_city, safe='')}/"
        f"{quote(to_city, safe='')}/{on_date.isoformat()}"
    )


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
