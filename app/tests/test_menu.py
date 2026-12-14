from __future__ import annotations

from app.core.ui import main_menu_inline, main_menu_reply_kb
from app.modules import movies, transport
from app.modules.transport.keyboards import transport_menu_kb
from app.modules.transport.router import _looks_like_city, _usage_text


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_main_menu_has_transport_sections_and_help() -> None:
    callbacks = _callbacks(main_menu_inline((transport.module,)))
    assert {
        "menu:transport",
        "menu:search",
        "menu:watches",
        "menu:help",
    } <= callbacks


def test_transport_menu_has_search_and_back() -> None:
    callbacks = _callbacks(transport_menu_kb())
    assert {
        "menu:search_train",
        "menu:search_bus",
        "menu:search_all",
        "menu:watches",
        "menu:hint",
        "menu:main",
    } <= callbacks


def test_partial_city_detection() -> None:
    assert _looks_like_city("Минск")
    assert _looks_like_city("  Гомель  ")
    assert not _looks_like_city("Минск Гомель")
    assert not _looks_like_city("20.12")
    assert not _looks_like_city("М")


def test_usage_text_contains_format_and_input() -> None:
    text = _usage_text("transport_bus", "Минск")
    assert "/transport_bus Минск Гомель 20.12" in text
    assert "Минск" in text
    assert "Дата необязательна" in text


def test_main_menu_has_movies_section() -> None:
    callbacks = _callbacks(main_menu_inline((transport.module, movies.module)))
    assert "menu:movies" in callbacks


def test_reply_menu_has_home_and_sections() -> None:
    texts = {
        button.text
        for row in main_menu_reply_kb().keyboard
        for button in row
    }
    assert {
        "🏠 Меню",
        "🔎 Поиск",
        "📋 Задачи",
        "🎬 Кино",
        "🔔 Наблюдения",
        "❓ Помощь",
    } <= texts


def test_transport_screens_have_tasks_shortcut() -> None:
    from app.modules.transport.keyboards import (
        transfer_confirm_kb,
        transport_kb,
        watches_kb,
    )

    for keyboard in (transport_menu_kb(), transport_kb(), watches_kb([])):
        assert "tasks:main" in _callbacks(keyboard)
    assert "tasks:main" in _callbacks(transfer_confirm_kb("token"))
