"""Модуль задач с Google Tasks и голосовым вводом."""

from __future__ import annotations

from aiogram import Bot, Router

from app.core.commands import CommandInfo
from app.core.module import MenuItem, Module
from app.core.scheduler import Scheduler

from . import router as handlers_router
from . import storage
from .jobs import run_cleanup, run_digests, run_reminders

router = Router(name="tasks")
router.include_router(handlers_router.router)


async def setup(bot: Bot, scheduler: Scheduler) -> None:
    await storage.init_db()
    scheduler.every("tasks-digests", 60, lambda: run_digests(bot))
    scheduler.every("tasks-reminders", 60, lambda: run_reminders(bot))
    scheduler.every("tasks-cleanup", 600, lambda: run_cleanup(bot))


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
