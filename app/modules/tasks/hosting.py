from __future__ import annotations

import logging
from datetime import date, timedelta

from aiogram import Bot

from app.core import clock, db as core_db, topics
from app.core.config import settings
from app.core.owner import get_owner_id

from . import google_tasks, storage
from .keyboards import hosting_kb

log = logging.getLogger(__name__)

TITLE = "Продлить сервер Bot-Hosting"
KV_TASK = "hosting_task_id"
KV_NOTIFIED = "hosting_notified"
REMIND_HOUR = 10


def link() -> str:
    return settings.hosting_url


def repeat_days() -> int:
    return max(1, settings.hosting_repeat_days)


def first_due() -> date:
    try:
        return date.fromisoformat(settings.hosting_first_due)
    except ValueError:
        return clock.today() + timedelta(days=repeat_days())


def notes() -> str:
    return f"Продлить: {link()}"


async def get_task(user_id: int):
    raw = await core_db.get_kv(KV_TASK)
    if not raw:
        return None
    try:
        task_id = int(raw)
    except ValueError:
        return None
    return await storage.get_task(task_id, user_id)


async def ensure(user_id: int):
    task = await get_task(user_id)
    if task is not None:
        return task

    due = first_due()
    remote_id = await google_tasks.create_task(TITLE, notes(), due)
    task = await storage.create_task(
        user_id,
        remote_id,
        TITLE,
        notes(),
        due,
        None,
        0,
        repeat_days=repeat_days(),
    )
    await core_db.set_kv(KV_TASK, str(task.id))
    log.info("Создана задача продления сервера: %s", task.id)
    return task


async def advance(user_id: int, days: int):
    task = await get_task(user_id)
    if task is None:
        task = await ensure(user_id)
    if task is None:
        return None

    base = task.due_date or clock.today()
    today = clock.today()
    if base < today:
        base = today
    new_due = base + timedelta(days=days)

    if task.status == "done" and task.remote_id:
        await google_tasks.reopen_task(task.remote_id)
        await storage.set_status(task.id, user_id, "open")
    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            TITLE,
            notes(),
            new_due,
        )
    await storage.set_due(task.id, user_id, new_due, None)
    await core_db.set_kv(KV_NOTIFIED, "")
    return await storage.get_task(task.id, user_id)


def status_text(task) -> str:
    due = task.due_date
    if due is None:
        when = "не задана"
        left = ""
    else:
        when = due.strftime("%d.%m.%Y")
        days = (due - clock.today()).days
        if days > 0:
            left = f"Осталось: {days} дн."
        elif days == 0:
            left = "Продлить нужно сегодня."
        else:
            left = f"Просрочено на {-days} дн."

    lines = [
        "🔁 <b>Продление сервера</b>",
        f"Срок: <b>{when}</b>",
    ]
    if left:
        lines.append(left)
    lines.append(f"Ссылка: {link()}")
    return "\n".join(lines)


async def run(bot: Bot) -> None:
    owner = await get_owner_id()
    if owner is None:
        return

    try:
        task = await get_task(owner)
    except Exception:
        log.exception("Не удалось прочитать задачу продления")
        return
    if task is None:
        return

    if task.is_done:
        await advance(owner, repeat_days())
        return

    now = clock.now()
    if task.due_date is None:
        return
    days_left = (task.due_date - now.date()).days
    if days_left > 1:
        return
    if now.hour < REMIND_HOUR:
        return

    today = now.date().isoformat()
    if await core_db.get_kv(KV_NOTIFIED) == today:
        return

    try:
        await topics.send(
            bot,
            topics.CALENDAR,
            status_text(task),
            reply_markup=hosting_kb(link()),
        )
    except Exception:
        log.exception("Не удалось отправить напоминание о продлении")
        return
    await core_db.set_kv(KV_NOTIFIED, today)
