from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from datetime import date, datetime, time as dt_time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlencode, urljoin

import httpx

from .. import php_serialize
from ..models import SeatOption, Trip
from .base import SourceUnavailable

log = logging.getLogger(__name__)

BASE = "https://pass.rw.by"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# Города, для которых коды станций уже известны. Остальные резолвим через autocomplete.
SEED_CITIES: dict[str, tuple[str, str]] = {
    "минск": ("Минск", "2100000"),
    "гомель": ("Гомель", "2100100"),
    "витебск": ("Витебск", "2100050"),
    "брест": ("Брест", "2100200"),
    "могилев": ("Могилёв", "2100150"),
    "гродно": ("Гродно", "2100070"),
    "полоцк": ("Полоцк", "2100190"),
}

CAR_TYPE_NAMES: dict[int, str] = {
    0: "Общие",
    1: "Общие",
    2: "Сидячие",
    3: "Плацкарт",
    4: "Купе",
    5: "Мягкий",
    6: "СВ",
}

GOOGLE_PROXY_BASE = "https://pass-rw-by.translate.goog"
GOOGLE_PROXY_SUFFIX = "&_x_tr_sl=ru&_x_tr_tl=en&_x_tr_hl=ru"

# Раздельные предохранители: прямой сайт и Google-прокси.
_DIRECT_DISABLED_UNTIL = 0.0
_PROXY_DISABLED_UNTIL = 0.0

# Кэш маршрутов на 5 минут, чтобы не дёргать сайт/прокси повторно.
_ROUTE_CACHE: dict[tuple[str, str, str], tuple[float, list[Trip]]] = {}
_CACHE_TTL = 300.0


class PassRwAdapter:
    name = "pass_rw"

    def __init__(
        self,
        min_interval: float = 3.0,
        timeout: float = 20.0,
        proxy: str | None = None,
        use_google_proxy: bool = True,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=BASE,
            timeout=httpx.Timeout(timeout, connect=3.0),
            proxy=proxy or None,
            follow_redirects=True,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
            },
        )
        self._min_interval = min_interval
        self._lock = asyncio.Lock()
        self._last_request = 0.0
        self._city_cache: dict[str, tuple[str, str] | None] = {}
        self._session_ready = False
        self._use_google_proxy = use_google_proxy

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _throttle(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_request)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request = time.monotonic()

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        global _DIRECT_DISABLED_UNTIL

        if time.monotonic() < _DIRECT_DISABLED_UNTIL:
            raise SourceUnavailable("БЧ: прямой сайт временно недоступен")

        await self._throttle()
        last_error: Exception | None = None

        for attempt in range(2):
            try:
                response = await self._client.request(method, url, **kwargs)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # Скорее всего IP заблокирован сайтом — нет смысла долбить.
                _DIRECT_DISABLED_UNTIL = time.monotonic() + 600
                last_error = exc
                break
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < 1:
                    await asyncio.sleep(3)
                continue

            if self._is_challenge(response):
                if self._solve_challenge(response.text):
                    continue
                last_error = SourceUnavailable("pass.rw.by: не удалось разгадать JS-cookie")
                break

            if response.status_code == 429:
                last_error = SourceUnavailable("pass.rw.by: 429 Too Many Requests")
                await asyncio.sleep(20 * (attempt + 1))
                continue

            if response.status_code == 403:
                if self._solve_challenge(response.text):
                    continue
                last_error = SourceUnavailable("pass.rw.by: 403 Forbidden")
                break

            if response.status_code >= 500:
                last_error = SourceUnavailable(f"pass.rw.by: HTTP {response.status_code}")
                if attempt < 1:
                    await asyncio.sleep(5 * (attempt + 1))
                continue

            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                last_error = exc
                break

            self._failures = 0
            return response

        self._register_failure()
        detail = str(last_error).strip() if last_error else ""
        if not detail:
            detail = type(last_error).__name__ if last_error else "неизвестная ошибка"
        raise SourceUnavailable(detail)

    def _is_challenge(self, response: httpx.Response) -> bool:
        text = response.text
        return "hg-security=" in text and (
            "Verification" in text or "navigator.webdriver" in text
        )

    def _solve_challenge(self, html: str) -> bool:
        match = re.search(r'hg-security=([^;"]+)', html)
        if not match:
            return False
        self._client.cookies.set(
            "hg-security",
            match.group(1),
            domain="pass.rw.by",
            path="/",
        )
        log.debug("pass.rw.by: hg-security cookie updated")
        return True

    def _register_failure(self) -> None:
        global _DIRECT_DISABLED_UNTIL
        _DIRECT_DISABLED_UNTIL = time.monotonic() + 600
        log.warning("pass.rw.by: прямой сайт отключён на 10 минут")

    async def _ensure_session(self) -> None:
        if self._session_ready:
            return
        if time.monotonic() < _DIRECT_DISABLED_UNTIL:
            return
        try:
            await self._request("GET", "/ru/")
            self._session_ready = True
        except SourceUnavailable as exc:
            log.debug("pass.rw.by: прямой session не установлен: %s", exc)

    async def _get_google(
        self,
        url: str,
        *,
        expect_route: bool = False,
        expect_json: bool = False,
    ) -> str:
        global _PROXY_DISABLED_UNTIL

        if not self._use_google_proxy:
            raise SourceUnavailable("Google-прокси отключён")
        if time.monotonic() < _PROXY_DISABLED_UNTIL:
            raise SourceUnavailable("Google-прокси временно недоступен")

        await self._throttle()
        last_error: Exception | None = None
        request_url = url
        if expect_route:
            sep = "&" if "?" in url else "?"
            request_url = f"{url}{sep}_cb={int(time.time() * 1000)}"

        for attempt in range(3):
            try:
                response = await self._client.get(
                    request_url,
                    headers={"Referer": "https://translate.google.com/"},
                )
                response.raise_for_status()
                text = response.text

                if expect_route and len(text) < 20000:
                    raise SourceUnavailable("google: слишком короткая страница")
                if expect_json and not re.search(r"\[\{.*\}\]", text, re.S):
                    raise SourceUnavailable("google: нет JSON")

                return text
            except (httpx.HTTPError, SourceUnavailable) as exc:
                last_error = exc
                if attempt < 2:
                    sep = "&" if "?" in request_url else "?"
                    request_url = f"{url}{sep}_cb={int(time.time() * 1000)}"
                    await asyncio.sleep(1 + attempt)

        _PROXY_DISABLED_UNTIL = time.monotonic() + 300
        detail = str(last_error).strip() if last_error else ""
        if not detail:
            detail = type(last_error).__name__ if last_error else "неизвестная ошибка"
        raise SourceUnavailable(f"Google-прокси: {detail}")

    async def resolve_city(self, name: str) -> tuple[str, str] | None:
        key = _norm(name)
        if key in SEED_CITIES:
            return SEED_CITIES[key]
        if key in self._city_cache:
            return self._city_cache[key]

        data: list[Any] = []

        if time.monotonic() >= _DIRECT_DISABLED_UNTIL:
            try:
                await self._ensure_session()
                response = await self._request(
                    "GET",
                    "/ru/ajax/autocomplete/search/",
                    params={"term": name},
                    headers={
                        "X-Requested-With": "XMLHttpRequest",
                        "Referer": BASE + "/ru/",
                    },
                )
                payload = response.json()
                if isinstance(payload, list):
                    data = payload
            except (SourceUnavailable, ValueError) as exc:
                log.debug("pass.rw.by: autocomplete напрямую не сработал: %s", exc)

        if not data and self._use_google_proxy:
            try:
                text = await self._get_google(
                    google_autocomplete_url(name),
                    expect_json=True,
                )
                payload = extract_google_json(text)
                if isinstance(payload, list):
                    data = payload
            except (SourceUnavailable, ValueError) as exc:
                log.debug("pass.rw.by: autocomplete через Google не сработал: %s", exc)

        best = _pick_station(data, key)
        if best is None:
            self._city_cache[key] = None
            return None

        result = (str(best.get("value") or name), str(best["exp"]))
        self._city_cache[key] = result
        return result

    async def search(self, from_city: str, to_city: str, on_date: date) -> list[Trip]:
        from_resolved, to_resolved = await asyncio.gather(
            self.resolve_city(from_city),
            self.resolve_city(to_city),
        )
        if not from_resolved or not to_resolved:
            log.warning("pass.rw.by: не удалось определить станцию: %s -> %s", from_city, to_city)
            return []

        from_name, from_code = from_resolved
        to_name, to_code = to_resolved

        cache_key = (from_code, to_code, on_date.isoformat())
        cached = _ROUTE_CACHE.get(cache_key)
        if cached is not None and time.monotonic() - cached[0] < _CACHE_TTL:
            return cached[1]

        params = {
            "from": from_name,
            "to": to_name,
            "from_exp": from_code,
            "to_exp": to_code,
            "date": on_date.isoformat(),
        }

        # 1. Прямой сайт.
        if time.monotonic() >= _DIRECT_DISABLED_UNTIL:
            try:
                await self._ensure_session()
                response = await self._request(
                    "GET",
                    "/ru/route/",
                    params=params,
                    headers={"Referer": BASE + "/ru/"},
                )
                trips = _mark_via(
                    parse_trains(
                        response.text,
                        from_city=from_city,
                        to_city=to_city,
                        on_date=on_date,
                        from_code=from_code,
                        to_code=to_code,
                    ),
                    "direct",
                )
                _ROUTE_CACHE[cache_key] = (time.monotonic(), trips)
                return trips
            except SourceUnavailable as exc:
                log.warning("pass.rw.by: прямой запрос не сработал: %s", exc)

        # 2. Google Translate-прокси.
        if self._use_google_proxy:
            try:
                text = await self._get_google(
                    google_route_url(params),
                    expect_route=True,
                )
                trips = _mark_via(
                    parse_trains(
                        text,
                        from_city=from_city,
                        to_city=to_city,
                        on_date=on_date,
                        from_code=from_code,
                        to_code=to_code,
                    ),
                    "google",
                )
                _ROUTE_CACHE[cache_key] = (time.monotonic(), trips)
                return trips
            except SourceUnavailable as exc:
                log.warning("pass.rw.by: Google-прокси не сработал: %s", exc)

        raise SourceUnavailable(
            "БЧ недоступен: прямой сайт и Google-прокси не ответили"
        )


def _pick_station(data: list[Any], key: str) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    for item in data:
        if not isinstance(item, dict) or not item.get("exp"):
            continue
        if _norm(str(item.get("value", ""))) == key:
            best = item
            break
        if best is None:
            best = item
    return best


def extract_google_json(text: str) -> Any:
    match = re.search(r"\[\{.*\}\]", text, re.S)
    if not match:
        raise ValueError("в ответе Google-прокси нет JSON")
    return json.loads(match.group(0))


def google_route_url(params: dict[str, str]) -> str:
    return f"{GOOGLE_PROXY_BASE}/ru/route/?{urlencode(params)}{GOOGLE_PROXY_SUFFIX}"


def google_autocomplete_url(term: str) -> str:
    return (
        f"{GOOGLE_PROXY_BASE}/ru/ajax/autocomplete/search/?"
        f"{urlencode({'term': term})}{GOOGLE_PROXY_SUFFIX}"
    )


def google_search_url(from_city: str, to_city: str, on_date: date) -> str:
    from_name, from_code = SEED_CITIES.get(_norm(from_city), (from_city, ""))
    to_name, to_code = SEED_CITIES.get(_norm(to_city), (to_city, ""))
    params: dict[str, str] = {
        "from": from_name,
        "to": to_name,
        "date": on_date.isoformat(),
    }
    if from_code:
        params["from_exp"] = from_code
    if to_code:
        params["to_exp"] = to_code
    return f"{GOOGLE_PROXY_BASE}/ru/route/?{urlencode(params)}{GOOGLE_PROXY_SUFFIX}"


def parse_trains(
    html_text: str,
    *,
    from_city: str,
    to_city: str,
    on_date: date,
    from_code: str,
    to_code: str,
) -> list[Trip]:
    """Чистый парсер HTML БЧ. Не делает сетевых запросов."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_text, "html.parser")
    trips: list[Trip] = []

    for row in soup.select("div.sch-table__row[data-train-number]"):
        train_number = row.get("data-train-number")
        if not train_number:
            continue

        number_el = row.select_one(".train-number")
        display_number = (
            number_el.get_text(" ", strip=True)
            if number_el is not None
            else train_number
        )

        route_input = row.select_one("input.js-sch-item-route")
        route: dict[str, Any] | None = None
        if route_input is not None and route_input.get("value"):
            try:
                route = php_serialize.loads(route_input.get("value"))
            except php_serialize.PhpUnserializeError:
                log.warning("pass.rw.by: не удалось разобрать PHP-блок поезда %s", train_number)

        dep_text = route.get("from_time") if route else None
        arr_text = route.get("to_time") if route else None
        dep_el = row.select_one(".train-from-time")
        arr_el = row.select_one(".train-to-time")
        if dep_el is not None:
            dep_text = dep_el.get_text(" ", strip=True)
        if arr_el is not None:
            arr_text = arr_el.get_text(" ", strip=True)

        dep_time = _parse_hhmm(dep_text or "")
        arr_time = _parse_hhmm(arr_text or "")
        if dep_time is None or arr_time is None:
            continue

        travel_date = on_date
        if route and route.get("train_dep_date"):
            try:
                travel_date = date.fromisoformat(str(route["train_dep_date"]))
            except ValueError:
                travel_date = on_date

        departure = datetime.combine(travel_date, dep_time)
        arrival = datetime.combine(travel_date, arr_time)
        if arrival <= departure:
            arrival += timedelta(days=1)

        options = _parse_options(route, row)

        link = row.select_one("a.sch-table__route")
        buy_url = (
            urljoin(BASE, link.get("href"))
            if link is not None and link.get("href")
            else BASE + "/ru/route/"
        )

        train_id = row.get("data-train-id") or ""
        trip_key = hashlib.sha1(
            (
                f"pass_rw|{train_id or train_number}|{travel_date.isoformat()}|"
                f"{departure.strftime('%H:%M')}|{from_code}|{to_code}"
            ).encode("utf-8")
        ).hexdigest()[:16]

        trips.append(
            Trip(
                source="pass_rw",
                transport="train",
                from_city=from_city,
                to_city=to_city,
                departure=departure,
                arrival=arrival,
                duration=arrival - departure,
                carrier="БЖД",
                options=options,
                buy_url=buy_url,
                trip_key=trip_key,
                trip_number=display_number,
                raw={
                    "train_id": train_id,
                    "train_type": row.get("data-train-type"),
                    "selling": row.get("data-ticket_selling_allowed"),
                    "title": route.get("title") if route else None,
                },
            )
        )

    return _dedupe_trips(trips)


def _mark_via(trips: list[Trip], via: str) -> list[Trip]:
    for trip in trips:
        if trip.raw is not None:
            trip.raw["via"] = via
    return trips


def _dedupe_trips(trips: list[Trip]) -> list[Trip]:
    """Убирает дубли одного поезда с одинаковыми местами, оставляя раннее прибытие."""
    unique: dict[tuple[Any, ...], Trip] = {}
    for trip in trips:
        key = (
            trip.trip_number,
            trip.departure,
            tuple(
                (option.label, option.seats, option.price, option.currency)
                for option in trip.options
            ),
        )
        existing = unique.get(key)
        if existing is None or trip.arrival < existing.arrival:
            unique[key] = trip
    return sorted(unique.values(), key=lambda item: item.departure)


def _parse_options(route: dict[str, Any] | None, row: Any) -> list[SeatOption]:
    if route:
        options = _parse_php_options(route)
        if options:
            return options

    # Резервный путь: видимые HTML-блоки тарифов.
    options: list[SeatOption] = []
    for item in row.select(".sch-table__t-item"):
        name_el = item.select_one(".sch-table__t-name")
        quant_el = item.select_one(".sch-table__t-quant")
        price_el = item.select_one(".ticket-cost")
        currency_el = item.select_one(".ticket-currency")

        label = name_el.get_text(" ", strip=True) if name_el else "Места"
        seats = _first_int(quant_el.get_text(" ", strip=True)) if quant_el else None
        price = _first_decimal(price_el.get_text(" ", strip=True)) if price_el else None
        currency = currency_el.get_text(strip=True) if currency_el else None
        car_type = quant_el.get("data-car-type") if quant_el else None

        options.append(
            SeatOption(
                label=label or "Места",
                seats=seats,
                price=price,
                currency=currency,
                car_type=car_type,
            )
        )

    if not options:
        options = [SeatOption(label="Мест нет", seats=0, price=None, currency=None)]
    return options


def _parse_php_options(route: dict[str, Any]) -> list[SeatOption]:
    options: list[SeatOption] = []
    for place in php_serialize.as_list(route.get("places")):
        if not isinstance(place, dict):
            continue

        car_type = _safe_int(place.get("car_type")) or 0
        label = CAR_TYPE_NAMES.get(car_type, "Места")
        multi = php_serialize.as_list(place.get("price_multi"))

        if multi:
            for item in multi:
                if not isinstance(item, dict):
                    continue
                seats = _safe_int(item.get("places"))
                prices = php_serialize.as_list(item.get("prices"))
                price = _min_decimal(prices)
                options.append(
                    SeatOption(
                        label=label,
                        seats=seats,
                        price=price,
                        currency="BYN" if price is not None else None,
                        car_type=str(car_type),
                    )
                )
        else:
            seats = _safe_int(place.get("free_seats"))
            price = _decimal(place.get("price"))
            available = bool(place.get("available", True))
            if seats is None:
                # Места без нумерации: сайт не даёт число, только факт наличия.
                seats = 1 if available else 0
            options.append(
                SeatOption(
                    label=label,
                    seats=seats,
                    price=price,
                    currency="BYN" if price is not None else None,
                    car_type=str(car_type),
                )
            )

    return options


def _norm(value: str) -> str:
    return value.strip().lower().replace("ё", "е")


def fallback_url(from_city: str, to_city: str, on_date: date) -> str:
    """Прямая ссылка на поиск БЧ — на случай, если API/сайт недоступен боту."""
    from_name, from_code = SEED_CITIES.get(_norm(from_city), (from_city, ""))
    to_name, to_code = SEED_CITIES.get(_norm(to_city), (to_city, ""))
    params: dict[str, str] = {
        "from": from_name,
        "to": to_name,
        "date": on_date.isoformat(),
    }
    if from_code:
        params["from_exp"] = from_code
    if to_code:
        params["to_exp"] = to_code
    return f"{BASE}/ru/route/?{urlencode(params)}"


def public_search_url(
    from_city: str,
    to_city: str,
    on_date: date,
    *,
    via_google: bool = False,
) -> str:
    """Прямая ссылка на БЧ или через Google, если прямой сайт заблокирован."""
    if via_google:
        return google_search_url(from_city, to_city, on_date)
    return fallback_url(from_city, to_city, on_date)


def _parse_hhmm(text: str) -> dt_time | None:
    match = re.search(r"(\d{1,2}):(\d{2})", text)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return dt_time(hour, minute)


def _safe_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return None


def _min_decimal(values: list[Any]) -> Decimal | None:
    parsed = [_decimal(value) for value in values]
    parsed = [value for value in parsed if value is not None]
    return min(parsed) if parsed else None


def _first_int(text: str) -> int | None:
    match = re.search(r"\d+", text.replace(" ", ""))
    return int(match.group()) if match else None


def _first_decimal(text: str) -> Decimal | None:
    cleaned = text.replace(" ", "").replace("\xa0", "").replace(",", ".")
    match = re.search(r"\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    try:
        return Decimal(match.group())
    except InvalidOperation:
        return None
