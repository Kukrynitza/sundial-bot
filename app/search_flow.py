from __future__ import annotations

import html
import logging
import secrets
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from . import storage
from .adapters.atlasbus import search_url as atlas_search_url
from .adapters.pass_rw import public_search_url as bzd_public_url
from .formatting import format_journeys, format_results_page
from .keyboards import (
    calendar_kb,
    cities_kb,
    recent_kb,
    results_kb,
    transfer_confirm_kb,
    transfer_results_kb,
    transport_kb,
)
from .owner import is_owner
from .search import search_all
from .transfers import search_one_transfer

log = logging.getLogger(__name__)
router = Router()

MAX_DAYS = 90
MENU_TEXTS = {"🔎 Поиск", "🔔 Наблюдения", "❓ Помощь"}


class SearchStates(StatesGroup):
    from_text = State()
    to_text = State()


async def _allowed(event: Message | CallbackQuery) -> bool:
    return await is_owner(event.from_user.id)


async def start_search_flow(
    event: Message | CallbackQuery,
    state: FSMContext,
) -> None:
    """Публичная точка входа для reply-кнопки «🔎 Поиск»."""
    if not await _allowed(event):
        return
    await _start_search(event, state)


async def _render(event: Message | CallbackQuery, text: str, keyboard=None) -> None:
    if isinstance(event, CallbackQuery):
        if event.message is None:
            return
        try:
            await event.message.edit_text(
                text,
                reply_markup=keyboard,
                disable_web_page_preview=True,
            )
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc):
                return
        await event.message.answer(
            text,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    else:
        await event.answer(
            text,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )


def _esc(value: object) -> str:
    return html.escape(str(value or ""))


def _date_prompt(data: dict) -> str:
    return (
        "🔎 <b>Поиск билетов</b>\n\n"
        f"Откуда: <b>{_esc(data.get('from_city'))}</b>\n"
        f"Куда: <b>{_esc(data.get('to_city'))}</b>\n\n"
        "Выбери дату:"
    )


def _transport_prompt(data: dict) -> str:
    return (
        "🔎 <b>Поиск билетов</b>\n\n"
        f"Откуда: <b>{_esc(data.get('from_city'))}</b>\n"
        f"Куда: <b>{_esc(data.get('to_city'))}</b>\n"
        f"Дата: <b>{_esc(data.get('date'))}</b>\n\n"
        "Выбери транспорт:"
    )


async def _start_search(event: Message | CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    recent = await storage.get_recent_routes(event.from_user.id)
    if recent:
        await _render(
            event,
            "🔎 <b>Поиск билетов</b>\n\n"
            "Можно повторить недавний маршрут или начать новый:",
            recent_kb(recent),
        )
        return
    await _start_from(event, state)


async def _start_from(event: Message | CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.update_data(step="from")
    await _render(
        event,
        "🔎 <b>Поиск билетов</b>\n\n"
        "Выбери город <b>отправления</b> или введи его текстом:",
        cities_kb("from", back=False),
    )


async def _start_to(event: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("from_city"):
        await _start_from(event, state)
        return
    await state.update_data(to_city=None, step="to")
    await _render(
        event,
        "🔎 <b>Поиск билетов</b>\n\n"
        f"Откуда: <b>{_esc(data.get('from_city'))}</b>\n\n"
        "Выбери город <b>прибытия</b> или введи его текстом:",
        cities_kb("to"),
    )


async def _show_calendar(
    event: Message | CallbackQuery,
    state: FSMContext,
    year: int,
    month: int,
) -> None:
    data = await state.get_data()
    if not data.get("from_city") or not data.get("to_city"):
        await _start_from(event, state)
        return
    today = date.today()
    max_date = today + timedelta(days=MAX_DAYS)
    await state.update_data(step="date")
    await _render(
        event,
        _date_prompt(data),
        calendar_kb(year, month, today=today, max_date=max_date),
    )


async def _show_transport(event: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("date"):
        today = date.today()
        await _show_calendar(event, state, today.year, today.month)
        return
    await state.update_data(step="transport")
    await _render(event, _transport_prompt(data), transport_kb())


@router.message(Command("search"))
async def cmd_search(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await _start_search(message, state)


@router.callback_query(F.data == "search_start")
async def cb_search_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    # Старые сообщения с этой кнопкой тоже должны вести на выбор города,
    # иначе экран недавних маршрутов зацикливается.
    await _start_from(callback, state)


@router.callback_query(F.data == "search_new")
async def cb_search_new(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await _start_from(callback, state)


@router.callback_query(F.data.startswith("city_from:"))
async def cb_city_from(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    city = callback.data.split(":", 1)[1]
    await callback.answer()
    await state.update_data(from_city=city, step="to")
    await _start_to(callback, state)


@router.callback_query(F.data == "city_from_text")
async def cb_city_from_text(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.set_state(SearchStates.from_text)
    await _render(
        callback,
        "✏️ Введи город <b>отправления</b> одним сообщением:",
        None,
    )


@router.callback_query(F.data.startswith("city_to:"))
async def cb_city_to(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    city = callback.data.split(":", 1)[1]
    await callback.answer()
    await state.update_data(to_city=city, step="date")
    today = date.today()
    await _show_calendar(callback, state, today.year, today.month)


@router.callback_query(F.data == "city_to_text")
async def cb_city_to_text(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.set_state(SearchStates.to_text)
    await _render(
        callback,
        "✏️ Введи город <b>прибытия</b> одним сообщением:",
        None,
    )


@router.message(SearchStates.from_text, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_TEXTS))
async def msg_from_text(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    city = (message.text or "").strip()
    if len(city) < 2:
        await message.answer("Введи хотя бы 2 символа.")
        return
    try:
        await message.delete()
    except Exception:
        pass
    await state.update_data(from_city=city, step="to")
    await state.set_state(None)
    await _start_to(message, state)


@router.message(SearchStates.to_text, F.text, ~F.text.startswith("/"), ~F.text.in_(MENU_TEXTS))
async def msg_to_text(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    city = (message.text or "").strip()
    if len(city) < 2:
        await message.answer("Введи хотя бы 2 символа.")
        return
    try:
        await message.delete()
    except Exception:
        pass
    await state.update_data(to_city=city, step="date")
    await state.set_state(None)
    today = date.today()
    await _show_calendar(message, state, today.year, today.month)


@router.callback_query(F.data == "cal:noop")
async def cb_cal_noop(callback: CallbackQuery) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()


@router.callback_query(F.data.startswith("cal:prev:"))
async def cb_cal_prev(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    year, month = int(parts[2]), int(parts[3])
    month -= 1
    if month < 1:
        month = 12
        year -= 1
    await callback.answer()
    await _show_calendar(callback, state, year, month)


@router.callback_query(F.data.startswith("cal:next:"))
async def cb_cal_next(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    year, month = int(parts[2]), int(parts[3])
    month += 1
    if month > 12:
        month = 1
        year += 1
    await callback.answer()
    await _show_calendar(callback, state, year, month)


@router.callback_query(F.data.startswith("cal:day:"))
async def cb_cal_day(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    try:
        selected = date.fromisoformat(callback.data.split(":", 2)[2])
    except ValueError:
        await callback.answer("Некорректная дата", show_alert=True)
        return

    today = date.today()
    if selected < today or selected > today + timedelta(days=MAX_DAYS):
        await callback.answer("Эта дата недоступна", show_alert=True)
        return

    await callback.answer()
    await state.update_data(date=selected.isoformat(), step="transport")
    await _show_transport(callback, state)


@router.callback_query(F.data.startswith("transport:"))
async def cb_transport(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    mode = callback.data.split(":", 1)[1]
    if mode not in {"train", "bus", "all"}:
        await callback.answer("Неизвестный транспорт", show_alert=True)
        return
    await callback.answer()
    await _run_search(callback, state, mode)


async def _run_search(callback: CallbackQuery, state: FSMContext, mode: str) -> None:
    data = await state.get_data()
    from_city = data.get("from_city")
    to_city = data.get("to_city")
    date_text = data.get("date")
    if not from_city or not to_city or not date_text:
        await _start_from(callback, state)
        return

    try:
        on_date = date.fromisoformat(str(date_text))
    except ValueError:
        await _start_from(callback, state)
        return

    sources = None if mode == "all" else ({"pass_rw"} if mode == "train" else {"atlasbus"})

    await _render(callback, "🔎 Ищу билеты…")
    try:
        result = await search_all(from_city, to_city, on_date, sources=sources)
    except Exception as exc:
        log.exception("Ошибка поиска")
        await _render(callback, f"Ошибка поиска: {_esc(exc)}")
        return

    await storage.save_recent_route(
        callback.from_user.id,
        from_city,
        to_city,
        mode,
    )

    token = secrets.token_urlsafe(6)
    meta = {
        "from_city": from_city,
        "to_city": to_city,
        "date": on_date.isoformat(),
        "transport": mode,
        "errors": result.errors,
    }
    await storage.save_search(token, result.trips, meta)

    text, total_pages, page_items = format_results_page(
        result.trips,
        1,
        5,
        from_city=from_city,
        to_city=to_city,
        on_date=on_date,
        errors=result.errors,
    )

    atlas_url = (
        atlas_search_url(from_city, to_city, on_date)
        if mode in {"bus", "all"}
        else None
    )
    bzd_url = (
        bzd_public_url(from_city, to_city, on_date)
        if mode in {"train", "all"}
        else None
    )

    await _render(
        callback,
        text,
        results_kb(
            token,
            1,
            total_pages,
            page_items,
            atlas_url=atlas_url,
            bzd_url=bzd_url,
        ),
    )


@router.callback_query(F.data.startswith("transfer:"))
async def cb_transfer(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return

    token = callback.data.split(":", 1)[1]
    trips = await storage.get_search(token)
    meta = await storage.get_search_meta(token)
    if trips is None:
        await callback.answer("Поиск устарел, начни заново", show_alert=True)
        return

    from_city = str(meta.get("from_city", ""))
    to_city = str(meta.get("to_city", ""))
    try:
        on_date = date.fromisoformat(str(meta["date"]))
    except (KeyError, ValueError):
        await callback.answer("Поиск устарел, начни заново", show_alert=True)
        return

    await callback.answer()
    text = (
        "🧭 <b>Поиск с пересадками</b>\n\n"
        f"{_esc(from_city)} → {_esc(to_city)} · {on_date:%d.%m}\n\n"
        "Это несколько запросов и может занять 20–40 секунд."
    )
    await _render(callback, text, transfer_confirm_kb(token))


@router.callback_query(F.data.startswith("transfer_go:"))
async def cb_transfer_go(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return

    token = callback.data.split(":", 1)[1]
    trips = await storage.get_search(token)
    meta = await storage.get_search_meta(token)
    if trips is None:
        await callback.answer("Поиск устарел, начни заново", show_alert=True)
        return

    from_city = str(meta.get("from_city", ""))
    to_city = str(meta.get("to_city", ""))
    mode = str(meta.get("transport", "all"))
    try:
        on_date = date.fromisoformat(str(meta["date"]))
    except (KeyError, ValueError):
        await callback.answer("Поиск устарел, начни заново", show_alert=True)
        return

    sources = (
        None
        if mode == "all"
        else ({"pass_rw"} if mode == "train" else {"atlasbus"})
    )

    await callback.answer()
    await _render(callback, "🧭 Ищу варианты с пересадкой…")

    try:
        journeys = await search_one_transfer(from_city, to_city, on_date, sources)
    except Exception as exc:
        log.exception("Ошибка поиска пересадок")
        await _render(callback, f"Ошибка поиска пересадок: {_esc(exc)}")
        return

    text = format_journeys(journeys, from_city, to_city, on_date)

    legs = []
    seen: set[str] = set()
    for journey in journeys:
        for leg in journey.legs:
            if leg.trip_key not in seen:
                seen.add(leg.trip_key)
                legs.append(leg)

    leg_token = secrets.token_urlsafe(6)
    await storage.save_search(
        leg_token,
        legs,
        {
            "from_city": from_city,
            "to_city": to_city,
            "date": on_date.isoformat(),
            "transport": mode,
            "errors": {},
        },
    )

    await state.update_data(
        from_city=from_city,
        to_city=to_city,
        date=on_date.isoformat(),
        step="results",
    )

    await _render(
        callback,
        text,
        transfer_results_kb(leg_token, token, legs),
    )


@router.callback_query(F.data.startswith("page:"))
async def cb_page(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 3:
        return
    token = parts[1]
    try:
        page = int(parts[2])
    except ValueError:
        return

    trips = await storage.get_search(token)
    meta = await storage.get_search_meta(token)
    if trips is None:
        await callback.answer("Поиск устарел, начни заново", show_alert=True)
        return

    from_city = str(meta.get("from_city", ""))
    to_city = str(meta.get("to_city", ""))
    mode = str(meta.get("transport", "all"))
    errors = meta.get("errors", {})
    if not isinstance(errors, dict):
        errors = {}
    try:
        on_date = date.fromisoformat(str(meta["date"]))
    except (KeyError, ValueError):
        await callback.answer("Поиск устарел, начни заново", show_alert=True)
        return

    total_pages = max(1, (len(trips) + 4) // 5) if trips else 1
    page = max(1, min(page, total_pages))

    text, total_pages, page_items = format_results_page(
        trips,
        page,
        5,
        from_city=from_city,
        to_city=to_city,
        on_date=on_date,
        errors=errors,
    )

    atlas_url = (
        atlas_search_url(from_city, to_city, on_date)
        if mode in {"bus", "all"}
        else None
    )
    bzd_url = (
        bzd_public_url(from_city, to_city, on_date)
        if mode in {"train", "all"}
        else None
    )

    await callback.answer()
    await _render(
        callback,
        text,
        results_kb(
            token,
            page,
            total_pages,
            page_items,
            atlas_url=atlas_url,
            bzd_url=bzd_url,
        ),
    )


@router.callback_query(F.data.startswith("recent:"))
async def cb_recent(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    try:
        route_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        return
    route = await storage.get_recent_route(route_id, callback.from_user.id)
    if route is None:
        await callback.answer("Маршрут не найден", show_alert=True)
        return

    await callback.answer()
    await state.update_data(
        from_city=route["from_city"],
        to_city=route["to_city"],
        step="date",
    )
    today = date.today()
    await _show_calendar(callback, state, today.year, today.month)


@router.callback_query(F.data == "flow_back")
async def cb_flow_back(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    data = await state.get_data()
    step = data.get("step")
    await callback.answer()

    if step == "to":
        await _start_from(callback, state)
    elif step == "date":
        await _start_to(callback, state)
    elif step in {"transport", "results"}:
        today = date.today()
        await _show_calendar(callback, state, today.year, today.month)
    else:
        await _start_from(callback, state)


@router.callback_query(F.data == "flow_date")
async def cb_flow_date(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    today = date.today()
    await _show_calendar(callback, state, today.year, today.month)


@router.callback_query(F.data == "flow_cancel")
async def cb_flow_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await state.clear()
    await callback.answer()
    await _render(callback, "Отменено. /search — начать новый поиск.")
