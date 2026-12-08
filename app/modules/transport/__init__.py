"""Первый модуль бота: поиск и наблюдение за билетами."""

from __future__ import annotations

from aiogram import Bot, Router

from app.core.commands import CommandInfo
from app.core.module import MenuItem, Module
from app.core.scheduler import Scheduler

from . import router as handlers_router
from . import search_flow, storage
from .jobs import check_watches
from .parser import query_help

router = Router(name="transport")
router.include_router(search_flow.router)
router.include_router(handlers_router.router)


async def setup(bot: Bot, scheduler: Scheduler) -> None:
    await storage.init_db()
    scheduler.every("transport-watches", 60, lambda: check_watches(bot))


module = Module(
    name="transport",
    router=router,
    menus=(
        MenuItem("🚆 Транспорт", "menu:transport", row=0),
        MenuItem("🔎 Поиск", "menu:search", row=0),
        MenuItem("🔔 Наблюдения", "menu:watches", row=1),
    ),
    commands=(
        CommandInfo("transport", "Меню транспорта", order=20),
        CommandInfo("transport_search", "Поиск билетов по кнопкам", order=30),
        CommandInfo(
            "transport_bus",
            "Только автобусы: /transport_bus Минск Гомель 20.12",
            order=40,
        ),
        CommandInfo(
            "transport_train",
            "Только поезда: /transport_train Минск Гомель 20.12",
            order=50,
        ),
        CommandInfo("transport_watches", "Мои наблюдения", order=60),
        CommandInfo("transport_stop", "Остановить все наблюдения", order=70),
    ),
    help_text=query_help(),
    setup=setup,
)
