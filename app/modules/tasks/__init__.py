"""Модуль задач с Google Tasks и голосовым вводом."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Router

from app.core.commands import CommandInfo
from app.core.module import MenuItem, Module
from app.core.owner import get_owner_id
from app.core.scheduler import Scheduler

from . import hosting
from . import router as handlers_router
from . import storage
from .jobs import run_cleanup, run_digests, run_reminders

log = logging.getLogger(__name__)

router = Router(name="tasks")
router.include_router(handlers_router.router)


async def setup(bot: Bot, scheduler: Scheduler) -> None:
    await storage.init_db()
    owner = await get_owner_id()
    if owner is not None:

        async def seed_hosting() -> None:
            try:
                await hosting.ensure(owner)
            except Exception:
                log.exception("Не удалось создать задачу продления сервера")

        asyncio.create_task(seed_hosting())
    scheduler.every("tasks-digests", 60, lambda: run_digests(bot))
    scheduler.every("tasks-reminders", 60, lambda: run_reminders(bot))
    scheduler.every("tasks-cleanup", 600, lambda: run_cleanup(bot))
    scheduler.every("tasks-hosting", 60, lambda: hosting.run(bot))


module = Module(
    name="tasks",
    router=router,
    menus=(MenuItem("📋 Задачи", "menu:tasks", row=2),),
    commands=(
        CommandInfo("tasks", "Задачи: меню", order=80),
        CommandInfo("tasks_add", "Добавить задачу голосом или текстом", order=81),
        CommandInfo("tasks_today", "Задачи на сегодня", order=82),
        CommandInfo("tasks_week", "Задачи на неделю", order=83),
        CommandInfo("tasks_inbox", "Задачи без даты", order=84),
        CommandInfo("hosting", "Продление сервера: статус и кнопки", order=90),
    ),
    help_text=(
        "📋 <b>Задачи</b>\n"
        "• /tasks — меню задач\n"
        "• /tasks_add — добавить голосом или текстом\n"
        "• /tasks_today — на сегодня\n"
        "• /tasks_week — на неделю\n"
        "• /tasks_inbox — без даты\n"
        "С периодом («с 10 до 12») получится мероприятие в календаре."
    ),
    setup=setup,
)
