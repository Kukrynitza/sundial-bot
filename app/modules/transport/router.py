from __future__ import annotations

import html
import logging
import secrets

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.core import topics
from app.core.config import settings
from app.core.owner import is_owner
from app.core.ui import back_to_menu_kb, main_menu_reply_kb, nav_rows, render

from . import search_flow, storage
from .formatting import format_result_html, format_watch_line, split_for_telegram
from .keyboards import transport_menu_kb, watches_kb, watch_keyboard
from .parser import Query, parse_query, query_help
from .search import search_all

log = logging.getLogger(__name__)
router = Router(name="transport")


async def _show_watches(event: Message | CallbackQuery, user_id: int) -> None:
    watches = await storage.list_watches(user_id)
    if not watches:
        await render(
            event,
            "Нет активных наблюдений. Найди проданный рейс и нажми «Следить».",
            back_to_menu_kb(),
        )
        return

    lines = [
        "🔔 <b>Мои наблюдения</b>",
        "",
        "Нажми на наблюдение, чтобы остановить его.",
    ]
    for watch in watches:
        lines.append("• " + format_watch_line(watch))
    await render(event, "\n".join(lines), watches_kb(watches))


async def run_text_search(
    message: Message,
    query: Query,
    *,
    sources: set[str] | None = None,
) -> None:
    status = await message.answer("🔎 Ищу билеты…")
    try:
        result = await search_all(
            query.from_city,
            query.to_city,
            query.on_date,
            sources=sources,
        )
    except Exception as exc:
        log.exception("Ошибка поиска")
        await status.edit_text(f"Ошибка поиска: {exc}")
        return

    text = format_result_html(
        result,
        query.from_city,
        query.to_city,
        query.on_date,
    )
    chunks = split_for_telegram(text)

    token = secrets.token_urlsafe(6)
    await storage.save_search(token, result.trips)
    keyboard = watch_keyboard(result.trips, token)

    try:
        await status.edit_text(
            chunks[0],
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    except TelegramBadRequest:
        await status.edit_text(chunks[0], disable_web_page_preview=True)

    for chunk in chunks[1:]:
        await message.answer(chunk, disable_web_page_preview=True)


def _command_args(message: Message) -> str:
    parts = (message.text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def _looks_like_city(value: str) -> bool:
    value = value.strip()
    return (
        len(value) >= 2
        and len(value.split()) == 1
        and not any(char.isdigit() for char in value)
    )


def _usage_text(command: str, args: str | None = None) -> str:
    example = f"/{command} Минск Гомель 20.12"
    lines = [
        "💡 <b>Подсказка</b>",
        "",
        f"Формат: <code>{html.escape(example)}</code>",
        "Дата необязательна — без неё ищу на сегодня.",
    ]
    if args:
        lines.extend(["", f"Ты ввёл: <code>{html.escape(args)}</code>"])
    return "\n".join(lines)


def _transport_menu_text() -> str:
    return (
        "🚆 <b>Транспорт</b>\n\n"
        "💡 Можно сразу: <code>/transport Минск Гомель 20.12</code>\n\n"
        "Выбери действие:"
    )


@router.message(Command("transport"))
async def cmd_transport(message: Message, state: FSMContext) -> None:
    if not await is_owner(message.from_user.id):
        return
    args = _command_args(message)
    if args:
        query = parse_query(args)
        if query is None:
            if _looks_like_city(args):
                await search_flow.start_search_flow_from_city(
                    message, state, args, mode="all"
                )
                return
            await message.answer(
                _usage_text("transport", args),
                reply_markup=main_menu_reply_kb(),
            )
            return
        await run_text_search(message, query)
        return
    await message.answer(
        _transport_menu_text(),
        reply_markup=transport_menu_kb(),
    )


@router.message(Command("transport_bus"))
async def cmd_bus(message: Message, state: FSMContext) -> None:
    if not await is_owner(message.from_user.id):
        return
    args = _command_args(message)
    if args:
        query = parse_query(args)
        if query is None:
            if _looks_like_city(args):
                await search_flow.start_search_flow_from_city(
                    message, state, args, mode="bus"
                )
                return
            await message.answer(
                _usage_text("transport_bus", args),
                reply_markup=main_menu_reply_kb(),
            )
            return
        await run_text_search(message, query, sources={"atlasbus"})
        return
    await search_flow.start_search_flow(message, state, mode="bus")


@router.message(Command("transport_train"))
async def cmd_train(message: Message, state: FSMContext) -> None:
    if not await is_owner(message.from_user.id):
        return
    args = _command_args(message)
    if args:
        query = parse_query(args)
        if query is None:
            if _looks_like_city(args):
                await search_flow.start_search_flow_from_city(
                    message, state, args, mode="train"
                )
                return
            await message.answer(
                _usage_text("transport_train", args),
                reply_markup=main_menu_reply_kb(),
            )
            return
        await run_text_search(message, query, sources={"pass_rw"})
        return
    await search_flow.start_search_flow(message, state, mode="train")


@router.message(Command("transport_watches"))
async def cmd_watches(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await _show_watches(message, message.from_user.id)


@router.message(Command("transport_stop"))
async def cmd_stop(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    count = await storage.deactivate_all_watches(message.from_user.id)
    await message.answer(
        f"Остановлено наблюдений: {count}.",
        reply_markup=main_menu_reply_kb(),
    )


@router.message(F.text == "🔎 Поиск")
async def menu_search(message: Message, state: FSMContext) -> None:
    if not await is_owner(message.from_user.id):
        return
    await search_flow.start_search_flow(message, state)


@router.message(F.text == "🔔 Наблюдения")
async def menu_watches(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await _show_watches(message, message.from_user.id)


@router.callback_query(F.data == "menu:transport")
async def cb_menu_transport(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await render(
        callback,
        _transport_menu_text(),
        transport_menu_kb(),
    )


@router.callback_query(F.data == "menu:hint")
async def cb_menu_hint(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await render(
        callback,
        _usage_text("transport")
        + "\n\n"
        "Можно и по кнопкам: выбери транспорт, города и дату.",
        transport_menu_kb(),
    )


@router.callback_query(F.data == "menu:search")
async def cb_menu_search(callback: CallbackQuery, state: FSMContext) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await search_flow.start_search_flow(callback, state)


@router.callback_query(F.data == "menu:search_train")
async def cb_menu_search_train(callback: CallbackQuery, state: FSMContext) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await search_flow.start_search_flow(callback, state, mode="train")


@router.callback_query(F.data == "menu:search_bus")
async def cb_menu_search_bus(callback: CallbackQuery, state: FSMContext) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await search_flow.start_search_flow(callback, state, mode="bus")


@router.callback_query(F.data == "menu:search_all")
async def cb_menu_search_all(callback: CallbackQuery, state: FSMContext) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await search_flow.start_search_flow(callback, state, mode="all")


@router.callback_query(F.data == "menu:watches")
async def cb_menu_watches(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await _show_watches(callback, callback.from_user.id)


@router.message(F.text.startswith("/"))
async def unknown_command(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await message.answer(
        "Неизвестная команда. Открой /menu.",
        reply_markup=main_menu_reply_kb(),
    )


@router.message(F.text, ~F.text.startswith("/"))
async def handle_text(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    if message.chat.type != "private":
        if not topics.enabled() or message.chat.id != settings.group_chat_id:
            return
        if topics.classify(message.message_thread_id) != topics.TRANSPORT:
            return

    query = parse_query(message.text)
    if query is None:
        await message.answer(query_help())
        return

    await run_text_search(message, query)


@router.callback_query(F.data.startswith("watch:"))
async def callback_watch(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return

    parts = callback.data.split(":")
    if len(parts) != 3:
        return
    token, index_text = parts[1], parts[2]

    trips = await storage.get_search(token)
    if trips is None:
        await callback.answer("Поиск устарел, повтори запрос.", show_alert=True)
        return

    try:
        trip = trips[int(index_text)]
    except (ValueError, IndexError):
        await callback.answer("Не нашёл этот рейс, повтори поиск.", show_alert=True)
        return

    watch_id = await storage.add_watch(
        callback.from_user.id,
        trip,
        trip.departure.date().isoformat(),
    )
    await callback.answer(f"Слежу за {trip.departure:%H:%M}")

    if callback.message is not None:
        await callback.message.answer(
            f"✅ Слежу за <b>{trip.departure:%H:%M}</b> · "
            f"{trip.from_city} → {trip.to_city}\n"
            "Остановить можно этой кнопкой, через «🔔 Наблюдения» внизу "
            "или командой /transport_stop.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="❌ Остановить",
                            callback_data=f"stop_watch:{watch_id}",
                        )
                    ],
                    *nav_rows(),
                ]
            ),
        )


@router.callback_query(F.data.startswith("watch_all:"))
async def callback_watch_all(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return

    token = callback.data.split(":", 1)[1]
    trips = await storage.get_search(token)
    if trips is None:
        await callback.answer("Поиск устарел, начни заново", show_alert=True)
        return

    count = 0
    for trip in trips:
        if trip.is_sold_out:
            await storage.add_watch(
                callback.from_user.id,
                trip,
                trip.departure.date().isoformat(),
            )
            count += 1

    if count:
        await callback.answer(f"Слежу за {count} участками")
    else:
        await callback.answer("Проданных участков нет")


async def _refresh_watches_message(callback: CallbackQuery) -> None:
    if callback.message is None:
        return
    watches = await storage.list_watches(callback.from_user.id)
    if not watches:
        try:
            await callback.message.edit_text(
                "Все наблюдения остановлены.",
                reply_markup=back_to_menu_kb(),
            )
        except TelegramBadRequest:
            pass
        return

    lines = [
        "🔔 <b>Мои наблюдения</b>",
        "",
        "Нажми на наблюдение, чтобы остановить его.",
    ]
    for watch in watches:
        lines.append("• " + format_watch_line(watch))
    try:
        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=watches_kb(watches),
        )
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("stop_watch:"))
async def callback_stop_watch(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return

    try:
        watch_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        return

    await storage.deactivate_watch(watch_id, callback.from_user.id)
    await callback.answer("Наблюдение остановлено")
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                "❌ Наблюдение остановлено.",
                reply_markup=back_to_menu_kb(),
            )
        except TelegramBadRequest:
            pass


@router.callback_query(F.data.startswith("unwatch:"))
async def callback_unwatch(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return

    try:
        watch_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        return

    await storage.deactivate_watch(watch_id, callback.from_user.id)
    await callback.answer("Наблюдение остановлено")
    await _refresh_watches_message(callback)


@router.callback_query(F.data == "unwatch_all")
async def callback_unwatch_all(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return

    count = await storage.deactivate_all_watches(callback.from_user.id)
    await callback.answer(f"Остановлено: {count}")
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                "Все наблюдения остановлены.",
                reply_markup=back_to_menu_kb(),
            )
        except TelegramBadRequest:
            pass


@router.callback_query(F.data.startswith("keep:"))
async def callback_keep(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return

    try:
        watch_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        return

    await storage.resume_watch(watch_id)
    await callback.answer("Продолжаю следить")


@router.callback_query(F.data.startswith("stop:"))
async def callback_stop(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return

    try:
        watch_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        return

    await storage.deactivate_watch(watch_id, callback.from_user.id)
    await callback.answer("Остановлено")
