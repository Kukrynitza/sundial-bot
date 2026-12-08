from __future__ import annotations

from app.core.ui import main_menu_inline, main_menu_reply_kb
from app.modules import transport
from app.modules.transport.keyboards import transport_menu_kb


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
        "menu:main",
    } <= callbacks


def test_reply_menu_has_home_and_sections() -> None:
    texts = {
        button.text
        for row in main_menu_reply_kb().keyboard
        for button in row
    }
    assert {"🏠 Меню", "🔎 Поиск", "🔔 Наблюдения", "❓ Помощь"} <= texts
