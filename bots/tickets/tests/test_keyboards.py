from __future__ import annotations

from datetime import date

from bots.tickets.keyboards import (
    calendar_kb,
    cities_kb,
    main_menu_kb,
    recent_kb,
    results_kb,
    transport_kb,
    watches_kb,
)
from bots.tickets.tests.helpers import make_trip


def _buttons(keyboard):
    return [button for row in keyboard.inline_keyboard for button in row]


def test_calendar_contains_today_and_navigation() -> None:
    keyboard = calendar_kb(
        2026,
        12,
        today=date(2026, 12, 7),
        max_date=date(2027, 3, 7),
    )
    callbacks = {button.callback_data for button in _buttons(keyboard)}

    assert "cal:day:2026-12-07" in callbacks
    assert "cal:day:2026-12-08" in callbacks
    assert "cal:day:2026-12-06" not in callbacks
    assert "cal:next:2026:12" in callbacks
    assert "cal:prev:2026:12" not in callbacks


def test_calendar_callback_data_fits_64_bytes() -> None:
    keyboard = calendar_kb(
        2026,
        12,
        today=date(2026, 12, 7),
        max_date=date(2027, 3, 7),
    )
    for button in _buttons(keyboard):
        if button.callback_data:
            assert len(button.callback_data.encode("utf-8")) <= 64


def test_cities_and_transport_keyboards() -> None:
    callbacks = {
        button.callback_data for button in _buttons(cities_kb("from", back=False))
    }
    assert "city_from:Минск" in callbacks
    assert "city_from_text" in callbacks
    assert "flow_cancel" in callbacks

    transport_callbacks = {button.callback_data for button in _buttons(transport_kb())}
    assert {"transport:train", "transport:bus", "transport:all"} <= transport_callbacks


def test_results_keyboard_has_watch_pagination_and_links() -> None:
    sold_out = make_trip(0, seats=0)
    keyboard = results_kb(
        "tok",
        2,
        3,
        [(0, sold_out)],
        atlas_url="https://atlasbus.by/example",
        bzd_url="https://pass.rw.by/example",
    )
    buttons = _buttons(keyboard)
    callbacks = {button.callback_data for button in buttons}
    urls = {button.url for button in buttons}

    assert "watch:tok:0" in callbacks
    assert "page:tok:1" in callbacks
    assert "page:tok:3" in callbacks
    assert "https://atlasbus.by/example" in urls
    assert "https://pass.rw.by/example" in urls


def test_results_keyboard_skips_watch_for_available_trip() -> None:
    available = make_trip(0, seats=5)
    keyboard = results_kb("tok", 1, 1, [(0, available)])
    callbacks = {button.callback_data for button in _buttons(keyboard)}
    assert "watch:tok:0" not in callbacks


def test_main_menu_keyboard() -> None:
    keyboard = main_menu_kb()
    texts = [button.text for row in keyboard.keyboard for button in row]
    assert "🔎 Поиск" in texts
    assert "🔔 Наблюдения" in texts
    assert "❓ Помощь" in texts


def test_watches_keyboard_has_stop_buttons() -> None:
    keyboard = watches_kb(
        [
            {"id": 1, "label": "09:28"},
            {"id": 2, "label": "10:00"},
        ]
    )
    callbacks = {button.callback_data for button in _buttons(keyboard)}
    assert "unwatch:1" in callbacks
    assert "unwatch:2" in callbacks
    assert "unwatch_all" in callbacks


def test_recent_keyboard_uses_new_search_callback() -> None:
    keyboard = recent_kb(
        [{"id": 1, "from_city": "Минск", "to_city": "Витебск"}]
    )
    callbacks = {button.callback_data for button in _buttons(keyboard)}
    assert "recent:1" in callbacks
    assert "search_new" in callbacks
    assert "search_start" not in callbacks
