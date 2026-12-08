from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from app.modules.transport.adapters.pass_rw import _dedupe_trips, parse_trains
from app.tests.helpers import make_trip

FIXTURE = Path(__file__).parent / "fixtures" / "route_minsk_gomel.html"


def test_parse_trains_from_real_fixture() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    trips = parse_trains(
        html,
        from_city="Минск",
        to_city="Гомель",
        on_date=date(2026, 10, 20),
        from_code="2100000",
        to_code="2100100",
    )

    assert len(trips) == 9

    first = trips[0]
    assert first.trip_number == "622Б"
    assert first.departure.strftime("%H:%M") == "00:28"
    assert first.arrival.strftime("%H:%M") == "07:29"
    assert first.options

    labels = {option.label for option in first.options}
    assert "Плацкарт" in labels
    assert "Купе" in labels

    seats = {option.seats for option in first.options}
    assert 31 in seats
    assert 39 in seats

    prices = {str(option.price) for option in first.options}
    assert "15.36" in prices
    assert "23.58" in prices


def test_sold_out_train_is_kept() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    trips = parse_trains(
        html,
        from_city="Минск",
        to_city="Гомель",
        on_date=date(2026, 10, 20),
        from_code="2100000",
        to_code="2100100",
    )

    sold_out = [trip for trip in trips if trip.is_sold_out]
    assert sold_out
    assert all(not trip.has_seats for trip in sold_out)


def test_dedupe_same_train_keeps_earliest_arrival() -> None:
    first = make_trip(0, transport="train", seats=5)
    second = make_trip(0, transport="train", seats=5)
    second.arrival = first.arrival + timedelta(minutes=11)
    second.duration = second.arrival - second.departure

    result = _dedupe_trips([first, second])

    assert len(result) == 1
    assert result[0].arrival == first.arrival
