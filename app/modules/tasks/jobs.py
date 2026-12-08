from __future__ import annotations

import logging
import time

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core import clock, db as core_db
from app.core.owner import get_owner_id

from . import google_tasks, service, storage
from .formatting import format_day_title, format_reminder, format_task_list
from .keyboards import task_list_kb, tasks_menu_kb
log = logging.getLogger(__name__)

MORNING_HOUR = 8
EVENING_HOUR = 21
CLEANUP_HOUR = 4
SYNC_INTERVAL = 300


async def run_digests(bot: Bot) -> None:
    owner = await get_owner_id()
    if owner is None:
        return
    now = clock.now()
    today = now.date().isoformat()

    if now.hour == MORNING_HOUR:
        await _morning(bot, owner, today)
    if now.hour == EVENING_HOUR:
        await _evening(bot, owner, today)


async def run_reminders(bot: Bot) -> None:
    owner = await get_owner_id()
    if owner is None:
        return

    raw = await core_db.get_kv("tasks_last_sync")
    if not raw or time.time() - float(raw) > SYNC_INTERVAL:
        try:
            await service.sync(owner)
        except google_tasks.GoogleTasksError:
            pass
        except Exception:
            log.exception("Не удалось синхронизировать задачи")
        finally:
            await core_db.set_kv("tasks_last_sync", str(time.time()))

    try:
        tasks = await service.reminder_tasks(owner)
    except Exception:
        log.exception("Не удалось получить напоминания")
        return

    for task in tasks:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Выполнено",
                        callback_data=f"task:done:{task.id}:today",
                    ),
                    InlineKeyboardButton(
                        text="➡️ +1 день",
                        callback_data=f"task:resched:{task.id}:today:plus1",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text="Открыть задачу",
                        callback_data=f"task:card:{task.id}:today",
                    ),
                    InlineKeyboardButton(
                        text="📋 Задачи",
                        callback_data="tasks:main",
                    ),
                ],
            ]
        )
        try:
            await bot.send_message(
                owner,
                format_reminder(task),
                reply_markup=keyboard,
            )
        except Exception:
            log.exception("Не удалось отправить напоминание по задаче %s", task.id)
            continue
        await storage.mark_reminded(task.id, owner)


async def run_cleanup(bot: Bot) -> None:
    now = clock.now()
    if now.hour != CLEANUP_HOUR:
        return
    owner = await get_owner_id()
    if owner is None:
        return
    today = now.date().isoformat()
    if await core_db.get_kv("tasks_cleanup_sent") == today:
        return
    try:
        removed = await service.cleanup(owner)
    except Exception:
        log.exception("Не удалось очистить старые записи")
        return
    await core_db.set_kv("tasks_cleanup_sent", today)
    if removed:
        log.info("Очищено старых записей: %s", removed)


async def _morning(bot: Bot, owner: int, today: str) -> None:
    if await core_db.get_kv("tasks_morning_sent") == today:
        return
    try:
        tasks = await service.list_today(owner)
    except google_tasks.GoogleTasksError as exc:
        log.warning("Утренний дайджест: %s", exc)
        return
    inbox = await storage.count_inbox(owner)
    if not tasks and not inbox:
        await core_db.set_kv("tasks_morning_sent", today)
        return

    lines = ["☀️ <b>Доброе утро</b>"]
    if tasks:
        lines.append(
            format_task_list(
                tasks,
                title=format_day_title(clock.today()),
                empty="На сегодня задач нет.",
            )
        )
    else:
        lines.append("📋 На сегодня задач нет.")
    if inbox:
        lines.append(f"\n📥 Входящие: <b>{inbox}</b>")

    try:
        await bot.send_message(
            owner,
            "\n".join(lines),
            reply_markup=task_list_kb(tasks, "today") if tasks else tasks_menu_kb(),
        )
    except Exception:
        log.exception("Не удалось отправить утренний дайджест")
        return
    await core_db.set_kv("tasks_morning_sent", today)


async def _evening(bot: Bot, owner: int, today: str) -> None:
    if await core_db.get_kv("tasks_evening_sent") == today:
        return
    try:
        tasks = await service.list_today(owner)
    except google_tasks.GoogleTasksError as exc:
        log.warning("Вечерний дайджест: %s", exc)
        return
    inbox = await storage.count_inbox(owner)
    if not tasks and not inbox:
        await core_db.set_kv("tasks_evening_sent", today)
        return

    lines = ["🌙 <b>Вечерний разбор</b>"]
    if tasks:
        lines.append(
            format_task_list(
                tasks,
                title=format_day_title(clock.today()),
                empty="На сегодня задач нет.",
            )
        )
    else:
        lines.append("📋 На сегодня всё закрыто.")
    if inbox:
        lines.append(f"\n📥 Входящие: <b>{inbox}</b>")

    try:
        await bot.send_message(
            owner,
            "\n".join(lines),
            reply_markup=(
                task_list_kb(tasks, "today", with_batch=True)
                if tasks
                else tasks_menu_kb()
            ),
        )
    except Exception:
        log.exception("Не удалось отправить вечерний дайджест")
        return
    await core_db.set_kv("tasks_evening_sent", today)
