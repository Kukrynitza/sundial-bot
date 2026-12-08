from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from app.modules.transport.adapters.atlasbus import AtlasBusAdapter
from app.modules.transport.formatting import (
    format_result_html,
    format_trip_notification,
    seats_label,
)
from app.modules.transport.models import SeatOption, Trip
from app.modules.transport.result import SearchResult


def make_trip(*, seats: int) -> Trip:
    departure = datetime(2026, 12, 8, 9, 28)
    arrival = departure + timedelta(hours=5, minutes=38)
    return Trip(
        source="pass_rw",
        transport="train",
        from_city="Минск",
        to_city="Гомель",
        departure=departure,
        arrival=arrival,
        duration=arrival - departure,
        carrier="БЖД",
        options=[
            SeatOption(label="Плацкарт", seats=seats, price=Decimal("23.58"), currency="BYN")
        ],
        buy_url="https://pass.rw.by/ru/route/",
        trip_key="abc",
        trip_number="622Б",
    )


def test_format_result_html_contains_train_and_price() -> None:
    result = SearchResult(trips=[make_trip(seats=3)])
    text = format_result_html(result, "Минск", "Гомель", date(2026, 12, 8))
    assert "Поезда" in text
    assert "622Б" in text
    assert "3 места" in text
    assert "23,58 BYN" in text


def test_format_notification() -> None:
    text = format_trip_notification(make_trip(seats=3))
    assert "Появились места" in text
    assert "Минск" in text
    assert "622Б" in text


def test_seats_label_plural() -> None:
    assert seats_label(1) == "1 место"
    assert seats_label(2) == "2 места"
    assert seats_label(5) == "5 мест"
    assert seats_label(11) == "11 мест"
    assert seats_label(21) == "21 место"
    assert seats_label(22) == "22 места"


def test_atlasbus_ride_mapping() -> None:
    adapter = AtlasBusAdapter.__new__(AtlasBusAdapter)
    ride = {
        "departure": "2026-12-08T06:15:00",
        "arrival": "2026-12-08T10:25:00",
        "freeSeats": 5,
        "price": 35,
        "currency": "BYN",
        "carrier": "ООО ЮнибусБел",
        "bus": {"mark": "Yutong", "model": "ZK6128H"},
        "id": "ims4-by:test:1:625144:620127",
        "name": "500-Ск Минск - Витебск",
    }
    trip = adapter._to_trip(ride, "Минск", "Витебск")
    assert trip is not None
    assert trip.transport == "bus"
    assert trip.options[0].seats == 5
    assert trip.options[0].price == Decimal("35")
    assert trip.trip_number == "500-Ск Минск - Витебск"
    assert trip.buy_url.startswith("https://atlasbus.by/booking/")
