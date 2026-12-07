from __future__ import annotations

import html
from datetime import date, datetime, timedelta
from decimal import Decimal

from .models import Journey, Trip
from .result import SearchResult

MONTHS = [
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

SOURCE_NAMES = {
    "atlasbus": "AtlasBus",
    "pass_rw": "БЧ",
}


def format_date_ru(value: date) -> str:
    return f"{value.day} {MONTHS[value.month - 1]}"


def format_duration(value: timedelta) -> str:
    total_minutes = max(0, int(value.total_seconds() // 60))
    hours, minutes = divmod(total_minutes, 60)
    if hours and minutes:
        return f"{hours} ч {minutes} м"
    if hours:
        return f"{hours} ч"
    return f"{minutes} м"


def format_price(price: Decimal | None, currency: str | None) -> str:
    if price is None:
        return "цена не указана"
    text = f"{price:.2f}".rstrip("0").rstrip(".")
    text = text.replace(".", ",")
    return f"{text} {currency}".strip()


def seats_label(seats: int | None) -> str:
    if seats is None:
        return "места не указаны"
    if seats <= 0:
        return "мест нет"

    last_two = seats % 100
    if 11 <= last_two <= 14:
        return f"{seats} мест"

    last = seats % 10
    if last == 1:
        return f"{seats} место"
    if 2 <= last <= 4:
        return f"{seats} места"
    return f"{seats} мест"


def arrival_label(trip: Trip) -> str:
    label = f"{trip.arrival:%H:%M}"
    if trip.arrival.date() > trip.departure.date():
        label += " (+1)"
    return label


def _group_trips(trips: list[Trip]) -> dict[str, list[Trip]]:
    groups: dict[str, list[Trip]] = {"train": [], "bus": []}
    for trip in trips:
        groups.setdefault(trip.transport, []).append(trip)
    return groups


def _trip_html(trip: Trip, *, include_buy_link: bool = True) -> list[str]:
    lines: list[str] = []
    head = (
        f"<b>{trip.departure:%H:%M} → {arrival_label(trip)}</b>"
        f" · {format_duration(trip.duration)}"
    )
    if trip.trip_number:
        head += f" · {html.escape(str(trip.trip_number).strip())}"
    lines.append(head)

    for option in trip.options:
        parts = [html.escape(option.label)]
        if option.seats is not None:
            parts.append(seats_label(option.seats))
        if option.price is not None:
            parts.append(format_price(option.price, option.currency))
        lines.append("  " + " · ".join(parts))

    if trip.carrier and trip.carrier not in {"БЖД"}:
        lines.append("  " + html.escape(trip.carrier.strip()))

    if include_buy_link:
        lines.append(f'  <a href="{html.escape(trip.buy_url)}">Купить</a>')
    return lines


def _trip_plain(trip: Trip) -> list[str]:
    lines: list[str] = []
    head = (
        f"{trip.departure:%H:%M} → {arrival_label(trip)}"
        f" · {format_duration(trip.duration)}"
    )
    if trip.trip_number:
        head += f" · {trip.trip_number.strip()}"
    lines.append(head)

    for option in trip.options:
        parts = [option.label]
        if option.seats is not None:
            parts.append(seats_label(option.seats))
        if option.price is not None:
            parts.append(format_price(option.price, option.currency))
        lines.append("  " + " · ".join(parts))

    if trip.carrier and trip.carrier not in {"БЖД"}:
        lines.append("  " + trip.carrier.strip())

    lines.append("  " + trip.buy_url)
    return lines


def _first_line(error: str) -> str:
    for line in error.splitlines():
        if line.strip():
            return line.strip()[:160]
    return "неизвестная ошибка"


def _friendly_error(error: str) -> str:
    lowered = error.lower()
    if any(word in lowered for word in ("connecttimeout", "connecterror", "блокиров", "all connection attempts")):
        return "временно недоступен: сайт не отвечает (похоже на блокировку IP)"
    if "429" in lowered or "too many requests" in lowered:
        return "слишком много запросов, нужно подождать"
    if "timeout" in lowered:
        return "не ответил вовремя"
    return _first_line(error)


def _errors_block(errors: dict[str, str]) -> list[str]:
    lines: list[str] = []
    for source, error in errors.items():
        name = SOURCE_NAMES.get(source, source)
        lines.append(f"⚠️ {html.escape(name)}: {html.escape(_friendly_error(error))}")
    return lines


def format_result_html(
    result: SearchResult,
    from_city: str,
    to_city: str,
    on_date: date,
) -> str:
    lines: list[str] = [
        f"<b>{html.escape(from_city)} → {html.escape(to_city)}</b>"
        f" · {format_date_ru(on_date)}",
    ]

    if result.errors:
        lines.extend(_errors_block(result.errors))

    if not result.trips:
        lines.append("")
        lines.append("Ничего не нашёл. Попробуй другую дату или соседний город.")
        return "\n".join(lines)

    groups = _group_trips(result.trips)
    titles = {"train": "🚆 Поезда", "bus": "🚌 Автобусы"}
    for transport in ("train", "bus"):
        trips = groups.get(transport, [])
        if not trips:
            continue
        lines.append("")
        lines.append(f"<b>{titles[transport]}</b>")
        for trip in trips:
            lines.append("")
            lines.extend(_trip_html(trip))

    return "\n".join(lines)


def format_result_plain(
    result: SearchResult,
    from_city: str,
    to_city: str,
    on_date: date,
) -> str:
    lines: list[str] = [
        f"{from_city} → {to_city} · {format_date_ru(on_date)}",
    ]

    for source, error in result.errors.items():
        name = SOURCE_NAMES.get(source, source)
        lines.append(f"⚠️ {name}: {_first_line(error)}")

    if not result.trips:
        lines.append("")
        lines.append("Ничего не нашёл.")
        return "\n".join(lines)

    groups = _group_trips(result.trips)
    titles = {"train": "🚆 Поезда", "bus": "🚌 Автобусы"}
    for transport in ("train", "bus"):
        trips = groups.get(transport, [])
        if not trips:
            continue
        lines.append("")
        lines.append(titles[transport])
        for trip in trips:
            lines.append("")
            lines.extend(_trip_plain(trip))

    return "\n".join(lines)


def format_trip_notification(trip: Trip) -> str:
    lines = [
        "🎉 <b>Появились места!</b>",
        (
            f"<b>{html.escape(trip.from_city)} → {html.escape(trip.to_city)}</b>"
            f" · {format_date_ru(trip.departure.date())}"
        ),
    ]
    lines.extend(_trip_html(trip, include_buy_link=False))
    return "\n".join(lines)


def format_watch_line(watch: dict) -> str:
    try:
        departure = datetime.fromisoformat(str(watch["departure"]))
    except (KeyError, ValueError):
        departure = None
    when = departure.strftime("%d.%m %H:%M") if departure else "?"
    return (
        f"{when} · {html.escape(str(watch.get('from_city', '')))} → "
        f"{html.escape(str(watch.get('to_city', '')))} · "
        f"{html.escape(str(watch.get('label', '')))}"
    )


def format_results_page(
    trips: list[Trip],
    page: int,
    per_page: int = 5,
    *,
    from_city: str,
    to_city: str,
    on_date: date,
    errors: dict[str, str],
) -> tuple[str, int, list[tuple[int, Trip]]]:
    total_pages = max(1, (len(trips) + per_page - 1) // per_page) if trips else 1
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    page_items = list(enumerate(trips[start : start + per_page], start=start))

    lines: list[str] = [
        (
            f"<b>{html.escape(from_city)} → {html.escape(to_city)}</b>"
            f" · {format_date_ru(on_date)}"
        ),
    ]
    if errors:
        lines.extend(_errors_block(errors))

    if not trips:
        lines.append("")
        if errors:
            lines.append(
                "Рейсов не нашёл, но часть источников недоступна. "
                "Проверь по ссылке ниже."
            )
        else:
            lines.append("Рейсов не нашёл.")
        return "\n".join(lines), 1, []

    for _, trip in page_items:
        icon = "🚆" if trip.transport == "train" else "🚌"
        block = _trip_html(trip, include_buy_link=False)
        lines.append("")
        lines.append(f"{icon} {block[0]}")
        lines.extend(block[1:])

    lines.append("")
    lines.append(f"Стр. {page}/{total_pages}")
    return "\n".join(lines), total_pages, page_items


def format_journeys(
    journeys: list[Journey],
    from_city: str,
    to_city: str,
    on_date: date,
) -> str:
    lines: list[str] = [
        (
            f"🧭 <b>{html.escape(from_city)} → {html.escape(to_city)}</b>"
            f" · {format_date_ru(on_date)}"
        ),
    ]

    if not journeys:
        lines.append("")
        lines.append("Вариантов с пересадкой не нашёл.")
        return "\n".join(lines)

    for index, journey in enumerate(journeys, 1):
        lines.append("")
        lines.append(
            f"<b>Вариант {index}</b> · через "
            f"{html.escape(', '.join(journey.transfer_cities))}"
        )

        for leg_index, leg in enumerate(journey.legs):
            icon = "🚆" if leg.transport == "train" else "🚌"
            head = (
                f"{icon} <b>{leg.departure:%H:%M} → {arrival_label(leg)}</b>"
                f" · {html.escape(leg.from_city)} → {html.escape(leg.to_city)}"
            )
            if leg.trip_number:
                head += f" · {html.escape(leg.trip_number.strip())}"
            lines.append(head)

            for option in leg.options:
                parts = [html.escape(option.label)]
                if option.seats is not None:
                    parts.append(seats_label(option.seats))
                if option.price is not None:
                    parts.append(format_price(option.price, option.currency))
                lines.append("  " + " · ".join(parts))

            if leg.carrier and leg.carrier != "БЖД":
                lines.append("  " + html.escape(leg.carrier.strip()))

            if leg_index < len(journey.legs) - 1:
                wait = journey.legs[leg_index + 1].departure - leg.arrival
                lines.append(f"  ⏳ Пересадка {format_duration(wait)}")

        total_parts = [f"⏱ {format_duration(journey.total_duration)}"]
        if journey.total_price is not None:
            total_parts.append(format_price(journey.total_price, journey.currency))
        if journey.min_seats is not None:
            if journey.min_seats > 0:
                total_parts.append(f"минимум {seats_label(journey.min_seats)}")
            else:
                total_parts.append("есть проданный участок")
        lines.append("  " + " · ".join(total_parts))

    return "\n".join(lines)


def split_for_telegram(text: str, limit: int = 3800) -> list[str]:
    """Делит длинный HTML на части по строкам, не разрывая теги."""
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for line in text.splitlines():
        line_len = len(line) + 1
        if current and current_len + line_len > limit:
            chunks.append("\n".join(current))
            current = []
            current_len = 0
        if line_len > limit:
            line = line[: limit - 1]
            line_len = len(line) + 1
        current.append(line)
        current_len += line_len

    if current:
        chunks.append("\n".join(current))
    return chunks
