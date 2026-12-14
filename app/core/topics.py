from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

from app.core import db as core_db
from app.core.config import settings
from app.core.owner import get_owner_id

log = logging.getLogger(__name__)

GENERAL = "general"
TRANSPORT = "transport"
CALENDAR = "calendar"
MOVIES = "movies"

_TOPIC_TITLES = {
    TRANSPORT: "Транспорт",
    CALENDAR: "Календарь",
    MOVIES: "Кино",
}

_threads: dict[str, int] = {}


def enabled() -> bool:
    return settings.group_chat_id is not None


def ready() -> bool:
    return (
        bool(_threads.get(TRANSPORT))
        and bool(_threads.get(CALENDAR))
        and bool(_threads.get(MOVIES))
    )


def classify(thread_id: int | None) -> str:
    if thread_id is not None:
        if _threads.get(TRANSPORT) == thread_id:
            return TRANSPORT
        if _threads.get(CALENDAR) == thread_id:
            return CALENDAR
        if _threads.get(MOVIES) == thread_id:
            return MOVIES
    return GENERAL


def thread_id(kind: str) -> int | None:
    return _threads.get(kind)


def reset() -> None:
    _threads.clear()


async def setup(bot: Bot) -> None:
    """Создаёт недостающие темы в группе и запоминает их id.

    Общего списка тем у Bot API нет, поэтому id храним в kv. Если тему удалить
    в Telegram, бот создаст её заново при следующем запуске.
    """
    _threads.clear()
    if not enabled():
        return

    chat_id = settings.group_chat_id
    try:
        chat = await bot.get_chat(chat_id)
    except Exception:
        log.exception("Не удалось получить группу %s", chat_id)
        return

    if not getattr(chat, "is_forum", False):
        log.warning(
            "Группа %s без включённых тем. Сообщения пойдут в General.",
            chat_id,
        )
        return

    for kind, title in _TOPIC_TITLES.items():
        saved = await core_db.get_kv(f"topic:{kind}")
        if saved:
            try:
                _threads[kind] = int(saved)
                continue
            except ValueError:
                pass
        try:
            topic = await bot.create_forum_topic(chat_id, name=title)
        except Exception:
            log.exception("Не удалось создать тему «%s»", title)
            continue
        _threads[kind] = topic.message_thread_id
        await core_db.set_kv(f"topic:{kind}", str(topic.message_thread_id))
        log.info("Создана тема «%s»: %s", title, topic.message_thread_id)


async def send(bot: Bot, kind: str, text: str, **kwargs) -> None:
    """Отправляет в тему группы, иначе в личку владельцу."""
    chat_id = settings.group_chat_id
    thread = _threads.get(kind)
    target = chat_id is not None and (kind == GENERAL or thread is not None)
    if target:
        try:
            await bot.send_message(
                chat_id,
                text,
                message_thread_id=thread,
                **kwargs,
            )
            return
        except TelegramBadRequest as exc:
            if "thread" in str(exc).lower():
                _threads.pop(kind, None)
                await core_db.set_kv(f"topic:{kind}", "")
                log.warning("Тема %s недоступна, вернусь в личку", kind)
            else:
                log.exception("Не удалось отправить сообщение в тему %s", kind)
        except Exception:
            log.exception("Не удалось отправить сообщение в тему %s", kind)

    owner = await get_owner_id()
    if owner is not None:
        await bot.send_message(owner, text, **kwargs)
