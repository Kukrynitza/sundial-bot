from __future__ import annotations

import logging

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.core import topics
from app.core.config import settings

log = logging.getLogger(__name__)

_HINTS = {
    topics.TRANSPORT: "Транспорт — в теме «Транспорт».",
    topics.CALENDAR: "Задачи и мероприятия — в теме «Календарь».",
    topics.MOVIES: "Кино — в теме «Кино».",
}

_ALLOWED_ANYWHERE = {"start", "chatid"}

_TRANSPORT_CALLBACKS = (
    "menu:transport",
    "menu:search",
    "menu:watches",
    "menu:hint",
    "transport:",
    "city_",
    "cal:",
    "page:",
    "unwatch",
    "watch",
    "transfer",
    "recent:",
    "flow_",
    "search_",
    "stop_watch:",
    "keep:",
    "stop:",
)

_TASK_CALLBACKS = ("menu:tasks", "tasks:", "task:", "draft:")
_MOVIE_CALLBACKS = ("menu:movies", "movies:")

_TEXT_TARGETS = {
    "📋 Задачи": topics.CALENDAR,
    "✅ Задачи": topics.CALENDAR,
    "🔎 Поиск": topics.TRANSPORT,
    "🔔 Наблюдения": topics.TRANSPORT,
    "🎬 Кино": topics.MOVIES,
}

_MENU_TEXTS = {"🏠 Меню", "❓ Помощь"}


def command_target(command: str) -> str | None:
    if command == "transport" or command.startswith("transport_"):
        return topics.TRANSPORT
    if command == "tasks" or command.startswith("tasks_"):
        return topics.CALENDAR
    if command == "hosting":
        return topics.CALENDAR
    if command == "movies" or command.startswith("movies_"):
        return topics.MOVIES
    return None


def callback_target(data: str) -> str | None:
    if data.startswith(_TASK_CALLBACKS):
        return topics.CALENDAR
    if data.startswith(_MOVIE_CALLBACKS):
        return topics.MOVIES
    if data.startswith(_TRANSPORT_CALLBACKS):
        return topics.TRANSPORT
    return None


class TopicGuardMiddleware(BaseMiddleware):
    """Не даёт командам и кнопкам работать не в своей теме группы."""

    async def __call__(self, handler, event: TelegramObject, data: dict):
        if not topics.enabled() or not topics.ready():
            return await handler(event, data)

        message: Message | None
        if isinstance(event, Message):
            message = event
        elif isinstance(event, CallbackQuery):
            message = event.message if isinstance(event.message, Message) else None
        else:
            message = None

        if message is None or message.chat.id != settings.group_chat_id:
            return await handler(event, data)

        topic = topics.classify(message.message_thread_id)

        if isinstance(event, CallbackQuery):
            target = callback_target(str(event.data or ""))
            if target is not None and target != topic:
                await event.answer("Это в другой теме", show_alert=True)
                return None
            return await handler(event, data)

        text = (message.text or "").strip()
        if not text.startswith("/"):
            if text in _MENU_TEXTS:
                await message.answer("Меню и настройки — в личке.")
                return None
            target = _TEXT_TARGETS.get(text)
            if target is not None and target != topic:
                await message.answer(_HINTS[target])
                return None
            return await handler(event, data)

        command = text[1:].split("@", 1)[0].split()[0].lower()
        if command in _ALLOWED_ANYWHERE:
            return await handler(event, data)
        if command == "menu":
            await message.answer("Меню и настройки — в личке.")
            return None

        target = command_target(command)
        if target is None:
            await message.answer("Команды работают в темах «Транспорт» и «Календарь».")
            return None
        if target != topic:
            await message.answer(_HINTS[target])
            return None
        return await handler(event, data)
