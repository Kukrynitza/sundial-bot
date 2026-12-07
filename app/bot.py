from __future__ import annotations

import asyncio
import logging
import secrets

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from . import search_flow, storage
from .config import settings
from .formatting import (
    format_result_html,
    format_watch_line,
    split_for_telegram,
)
from .keyboards import main_menu_kb, watches_kb
from .models import Trip
from .owner import claim_owner, is_owner
from .parser import parse_query, query_help
from .scheduler import scheduler_loop
from .search import search_all

log = logging.getLogger(__name__)

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    owner = await claim_owner(message.from_user.id)
    if message.from_user.id != owner:
        # Чужой человек: полная тишина.
        log.info("Игнорирую /start от %s", message.from_user.id)
        return

    await message.answer(
        "Привет! Я ищу билеты на поезда и автобусы по Беларуси.\n\n"
        "Кнопки внизу: «🔎 Поиск», «🔔 Наблюдения», «❓ Помощь».\n"
        "/search — поиск по кнопкам и календарю.\n"
        "/watches — мои наблюдения.\n"
        "Бот отвечает только владельцу.",
        reply_markup=main_menu_kb(),
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await message.answer(query_help(), reply_markup=main_menu_kb())


async def _send_watches(message: Message, user_id: int) -> None:
    watches = await storage.list_watches(user_id)
    if not watches:
        await message.answer(
            "Нет активных наблюдений. Найди проданный рейс и нажми «Следить».",
            reply_markup=main_menu_kb(),
        )
        return

    lines = [
        "🔔 <b>Мои наблюдения</b>",
        "",
        "Нажми на наблюдение, чтобы остановить его.",
    ]
    for watch in watches:
        lines.append("• " + format_watch_line(watch))
    await message.answer(
        "\n".join(lines),
        reply_markup=watches_kb(watches),
    )


@router.message(Command("watches"))
async def cmd_watches(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await _send_watches(message, message.from_user.id)


@router.message(Command("stop"))
async def cmd_stop(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    count = await storage.deactivate_all_watches(message.from_user.id)
    await message.answer(
        f"Остановлено наблюдений: {count}.",
        reply_markup=main_menu_kb(),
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
    await _send_watches(message, message.from_user.id)


@router.message(F.text == "❓ Помощь")
async def menu_help(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await message.answer(query_help(), reply_markup=main_menu_kb())


@router.message(Command("menu"))
async def cmd_menu(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await message.answer("Меню", reply_markup=main_menu_kb())


@router.message(F.text)
async def handle_text(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return

    query = parse_query(message.text)
    if query is None:
        await message.answer(query_help())
        return

    status = await message.answer("🔎 Ищу билеты…")
    try:
        result = await search_all(query.from_city, query.to_city, query.on_date)
    except Exception as exc:
        log.exception("Ошибка поиска")
        await status.edit_text(f"Ошибка поиска: {exc}")
        return

    text = format_result_html(result, query.from_city, query.to_city, query.on_date)
    chunks = split_for_telegram(text)

    token = secrets.token_urlsafe(6)
    await storage.save_search(token, result.trips)
    keyboard = _watch_keyboard(result.trips, token)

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
            "или командой /stop.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="❌ Остановить",
                            callback_data=f"stop_watch:{watch_id}",
                        )
                    ]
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
                reply_markup=None,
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
                reply_markup=None,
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
                reply_markup=None,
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


def _watch_keyboard(trips: list[Trip], token: str) -> InlineKeyboardMarkup | None:
    sold_out = [(index, trip) for index, trip in enumerate(trips) if trip.is_sold_out]
    if not sold_out:
        return None

    rows: list[list[InlineKeyboardButton]] = []
    for index, trip in sold_out[:8]:
        label = f"🔔 {trip.departure:%H:%M}"
        if trip.trip_number:
            label += f" {trip.trip_number.strip()[:12]}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"watch:{token}:{index}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN не задан в .env")

    await storage.init_db()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = Dispatcher()
    dispatcher.include_router(search_flow.router)
    dispatcher.include_router(router)

    scheduler_task = asyncio.create_task(scheduler_loop(bot))

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dispatcher.start_polling(bot)
    finally:
        scheduler_task.cancel()
        await asyncio.gather(scheduler_task, return_exceptions=True)
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
