from __future__ import annotations

import asyncio
import logging
import time
from datetime import date
from typing import Any

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from . import storage
from .adapters.atlasbus import AtlasBusAdapter
from .adapters.pass_rw import PassRwAdapter
from .config import settings
from .formatting import format_trip_notification
from .models import Trip
from .owner import get_owner_id

log = logging.getLogger(__name__)

ATLAS_INTERVAL = 600  # автобусы — раз в 10 минут
PASS_RW_INTERVAL = 900  # поезда — раз в 15 минут


def _is_due(watch: dict[str, Any], now: float) -> bool:
    interval = PASS_RW_INTERVAL if watch["source"] == "pass_rw" else ATLAS_INTERVAL
    last_checked = float(watch["last_checked"] or 0)
    return now - last_checked >= interval


async def scheduler_loop(bot: Bot) -> None:
    atlas = AtlasBusAdapter()
    pass_rw = PassRwAdapter(
        min_interval=3.0,
        proxy=settings.pass_rw_proxy or None,
        use_google_proxy=settings.pass_rw_use_google_proxy,
    )
    log.info("Планировщик наблюдений запущен")

    try:
        while True:
            try:
                await _tick(bot, atlas, pass_rw)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Ошибка в планировщике")
            await asyncio.sleep(60)
    finally:
        await asyncio.gather(
            atlas.aclose(),
            pass_rw.aclose(),
            return_exceptions=True,
        )


async def _tick(
    bot: Bot,
    atlas: AtlasBusAdapter,
    pass_rw: PassRwAdapter,
) -> None:
    await storage.expire_watches()
    watches = await storage.get_active_watches()
    if not watches:
        return

    now = time.time()
    due = [watch for watch in watches if _is_due(watch, now)]
    if not due:
        return

    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for watch in due:
        key = (
            watch["source"],
            watch["from_city"],
            watch["to_city"],
            watch["on_date"],
        )
        groups.setdefault(key, []).append(watch)

    for (source, from_city, to_city, on_date_text), group in groups.items():
        adapter = pass_rw if source == "pass_rw" else atlas
        try:
            on_date = date.fromisoformat(on_date_text)
        except ValueError:
            log.warning("Некорректная дата наблюдения: %s", on_date_text)
            for watch in group:
                await storage.update_watch_checked(int(watch["id"]), None)
            continue

        try:
            trips = await asyncio.wait_for(
                adapter.search(from_city, to_city, on_date),
                timeout=90,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning(
                "Наблюдение %s %s → %s: %s",
                source,
                from_city,
                to_city,
                exc,
            )
            for watch in group:
                await storage.update_watch_checked(int(watch["id"]), None)
            continue

        by_key = {trip.trip_key: trip for trip in trips}

        for watch in group:
            if not await storage.is_watch_active(int(watch["id"])):
                continue

            trip = by_key.get(str(watch["trip_key"]))
            if trip is None:
                await storage.update_watch_checked(int(watch["id"]), None)
                continue

            seats = trip.total_seats
            last_seats = watch["last_seats"]

            if trip.has_seats and (last_seats is None or last_seats == 0):
                # Пользователь мог остановить наблюдение, пока шёл запрос.
                if not await storage.is_watch_active(int(watch["id"])):
                    continue
                await _notify(bot, watch, trip)
                await storage.pause_watch(int(watch["id"]), seats)
            else:
                await storage.update_watch_checked(int(watch["id"]), seats)


async def _notify(bot: Bot, watch: dict[str, Any], trip: Trip) -> None:
    owner = await get_owner_id()
    if owner is None:
        log.warning("Владелец не задан, уведомление пропущено")
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Купить", url=trip.buy_url)],
            [
                InlineKeyboardButton(
                    text="Продолжать следить",
                    callback_data=f"keep:{watch['id']}",
                ),
                InlineKeyboardButton(
                    text="Стоп",
                    callback_data=f"stop:{watch['id']}",
                ),
            ],
        ]
    )

    try:
        await bot.send_message(
            owner,
            format_trip_notification(trip),
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        log.info("Уведомление отправлено: %s", watch["label"])
    except Exception:
        log.exception("Не удалось отправить уведомление")
