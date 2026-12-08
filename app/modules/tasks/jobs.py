from __future__ import annotations

import logging

from aiogram import Bot

from app.core import clock, db as core_db
from app.core.owner import get_owner_id

from . import storage
from .formatting import format_day_title, format_task_list
from .keyboards import task_list_kb

log = logging.getLogger(__name__)

MORNING_HOUR = 8
EVENING_HOUR = 21


async def run_digests(bot: Bot) -> None:
    owner = await get_owner_id()
    if owner is None:
        return
    now = clock.now()
    today = now.date().isoformat()

    if now.hour == MORNING_HOUR:
        await _send(bot, owner, today, "tasks_morning_sent", "☀️ <b>Доброе утро</b>")
    if now.hour == EVENING_HOUR:
        await _send(bot, owner, today, "tasks_evening_sent", "🌙 <b>Вечерний разбор</b>")


async def _send(
    bot: Bot,
    owner: int,
    today: str,
    key: str,
    greeting: str,
) -> None:
    if await core_db.get_kv(key) == today:
        return

    tasks = await storage.list_tasks(owner, on_date=clock.today())
    if not tasks:
        await core_db.set_kv(key, today)
        return

    text = (
        f"{greeting}\n\n"
        + format_task_list(
            tasks,
            title=format_day_title(clock.today()),
            empty="На сегодня задач нет.",
        )
    )
    try:
        await bot.send_message(owner, text, reply_markup=task_list_kb(tasks))
    except Exception:
        log.exception("Не удалось отправить дайджест задач")
        return
    await core_db.set_kv(key, today)
