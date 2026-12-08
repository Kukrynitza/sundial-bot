from __future__ import annotations

from datetime import date

from app.modules.transport.formatting import format_results_page
from app.tests.helpers import make_trip


def test_results_page_pagination() -> None:
    trips = [make_trip(index, hour=6 + index) for index in range(7)]
    text, total_pages, page_items = format_results_page(
        trips,
        2,
        5,
        from_city="Минск",
        to_city="Гомель",
        on_date=date(2026, 12, 8),
        errors={},
    )

    assert total_pages == 2
    assert "Стр. 2/2" in text
    assert len(page_items) == 2
    assert page_items[0][0] == 5


def test_no_trips_with_unavailable_source() -> None:
    text, total_pages, page_items = format_results_page(
        [],
        1,
        5,
        from_city="Минск",
        to_city="Гомель",
        on_date=date(2026, 12, 8),
        errors={"pass_rw": "ConnectTimeout"},
    )

    assert total_pages == 1
    assert page_items == []
    assert "БЧ" in text
    assert "недоступен" in text
    assert "часть источников недоступна" in text


def test_results_page_has_no_per_trip_buy_link() -> None:
    text, _, _ = format_results_page(
        [make_trip(0, seats=5)],
        1,
        5,
        from_city="Минск",
        to_city="Гомель",
        on_date=date(2026, 12, 8),
        errors={},
    )
    assert "Купить" not in text
