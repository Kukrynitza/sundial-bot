from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from app.modules.transport.formatting import format_journeys
from app.modules.transport.keyboards import transfer_results_kb
from app.modules.transport.models import Journey, SeatOption, Trip
from app.modules.transport.transfers import (
    build_journeys,
    candidate_hubs,
    rank_journeys,
)


def make_leg(
    from_city: str,
    to_city: str,
    departure: datetime,
    duration: timedelta,
    *,
    transport: str = "bus",
    seats: int = 5,
    price: str = "10",
    number: str = "T1",
) -> Trip:
    arrival = departure + duration
    return Trip(
        source="atlasbus" if transport == "bus" else "pass_rw",
        transport=transport,  # type: ignore[arg-type]
        from_city=from_city,
        to_city=to_city,
        departure=departure,
        arrival=arrival,
        duration=duration,
        carrier="Тест",
        options=[
            SeatOption(
                label="Автобус" if transport == "bus" else "Плацкарт",
                seats=seats,
                price=Decimal(price),
                currency="BYN",
            )
        ],
        buy_url="https://example.com",
        trip_key=f"{number}-{from_city}-{to_city}-{departure.isoformat()}",
        trip_number=number,
    )


def test_candidate_hubs_prefers_slutsk_for_soligorsk() -> None:
    hubs = candidate_hubs("Минск", "Солигорск")
    assert "Слуцк" in hubs
    assert "Минск" not in hubs
    assert len(hubs) <= 3


def test_build_journeys_rejects_tight_connection() -> None:
    first = make_leg(
        "Минск",
        "Слуцк",
        datetime(2026, 12, 9, 8, 0),
        timedelta(hours=2),
    )
    second = make_leg(
        "Слуцк",
        "Солигорск",
        datetime(2026, 12, 9, 10, 20),
        timedelta(hours=1),
    )

    assert build_journeys([first], [second], "Слуцк") == []


def test_build_journeys_accepts_connection_and_totals() -> None:
    first = make_leg(
        "Минск",
        "Слуцк",
        datetime(2026, 12, 9, 8, 0),
        timedelta(hours=2),
    )
    second = make_leg(
        "Слуцк",
        "Солигорск",
        datetime(2026, 12, 9, 10, 40),
        timedelta(hours=1),
    )

    journeys = build_journeys([first], [second], "Слуцк")

    assert len(journeys) == 1
    journey = journeys[0]
    assert journey.transfer_cities == ["Слуцк"]
    assert journey.total_duration == timedelta(hours=3, minutes=40)
    assert journey.total_price == Decimal("20")
    assert journey.currency == "BYN"
    assert journey.min_seats == 5


def test_rank_journeys_shortest_first() -> None:
    short = Journey(
        legs=[make_leg("A", "B", datetime(2026, 12, 9, 8, 0), timedelta(hours=2))],
        transfer_cities=[],
        total_duration=timedelta(hours=2),
        total_price=Decimal("10"),
        currency="BYN",
        min_seats=5,
    )
    long = Journey(
        legs=[make_leg("A", "B", datetime(2026, 12, 9, 8, 0), timedelta(hours=5))],
        transfer_cities=[],
        total_duration=timedelta(hours=5),
        total_price=Decimal("10"),
        currency="BYN",
        min_seats=5,
    )

    assert rank_journeys([long, short])[0] is short


def test_format_journeys_contains_transfer_text() -> None:
    first = make_leg(
        "Минск",
        "Слуцк",
        datetime(2026, 12, 9, 8, 0),
        timedelta(hours=2),
    )
    second = make_leg(
        "Слуцк",
        "Солигорск",
        datetime(2026, 12, 9, 10, 40),
        timedelta(hours=1),
    )
    journey = build_journeys([first], [second], "Слуцк")[0]

    text = format_journeys([journey], "Минск", "Солигорск", date(2026, 12, 9))

    assert "Вариант 1" in text
    assert "Пересадка" in text
    assert "Слуцк" in text
    assert "BYN" in text


def test_transfer_results_keyboard_has_watch_buttons() -> None:
    sold_out = make_leg(
        "Минск",
        "Слуцк",
        datetime(2026, 12, 9, 8, 0),
        timedelta(hours=2),
        seats=0,
    )
    keyboard = transfer_results_kb("leg-token", "origin-token", [sold_out])
    callbacks = {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }

    assert "watch:leg-token:0" in callbacks
    assert "watch_all:leg-token" in callbacks
    assert "transfer_go:origin-token" in callbacks
    assert "flow_date" in callbacks
    assert "flow_cancel" in callbacks
