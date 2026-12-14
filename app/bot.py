from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.core import topics
from app.core.commands import collect_commands
from app.core.config import settings
from app.core.db import init_core
from app.core.scheduler import Scheduler
from app.core.topic_guard import TopicGuardMiddleware
from app.core.ui import build_ui_router
from app.modules import movies, tasks, transport

log = logging.getLogger(__name__)

MODULES = (tasks.module, movies.module, transport.module)


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN не задан в .env")

    await init_core()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = Dispatcher()
    guard = TopicGuardMiddleware()
    dispatcher.message.middleware(guard)
    dispatcher.callback_query.middleware(guard)
    dispatcher.include_router(build_ui_router(MODULES))
    for module in MODULES:
        dispatcher.include_router(module.router)

    scheduler = Scheduler()
    for module in MODULES:
        if module.setup is not None:
            await module.setup(bot, scheduler)

    try:
        commands = collect_commands(MODULES)
        await bot.set_my_commands(commands)
        log.info("Подсказки команд установлены: %s", ", ".join(c.command for c in commands))
    except Exception:
        log.exception("Не удалось установить подсказки команд")

    try:
        await topics.setup(bot)
    except Exception:
        log.exception("Не удалось подготовить темы группы")

    scheduler_task = asyncio.create_task(scheduler.run())

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        await dispatcher.start_polling(bot)
    finally:
        scheduler_task.cancel()
        await asyncio.gather(scheduler_task, return_exceptions=True)
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
