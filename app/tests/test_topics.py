from __future__ import annotations

from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest

from app.core import topics
from app.core.config import settings


class FakeBot:
    def __init__(self) -> None:
        self.sent: list[tuple] = []
        self.topics: list[str] = []
        self.counter = 10

    async def send_message(self, chat_id: int, text: str, **kwargs) -> None:
        self.sent.append((chat_id, text, kwargs))

    async def get_chat(self, chat_id: int):
        return SimpleNamespace(id=chat_id, is_forum=True)

    async def create_forum_topic(self, chat_id: int, name: str):
        self.topics.append(name)
        self.counter += 1
        return SimpleNamespace(message_thread_id=self.counter)


@pytest.fixture(autouse=True)
def _reset(monkeypatch) -> None:
    topics.reset()
    monkeypatch.setattr(settings, "group_chat_id", None)


@pytest.mark.asyncio
async def test_send_without_group_goes_to_owner(monkeypatch) -> None:
    async def owner() -> int:
        return 42

    monkeypatch.setattr(topics, "get_owner_id", owner)
    bot = FakeBot()
    await topics.send(bot, topics.TRANSPORT, "привет")
    assert bot.sent == [(42, "привет", {})]


def test_classify_maps_threads() -> None:
    topics._threads[topics.TRANSPORT] = 11
    topics._threads[topics.CALENDAR] = 12
    topics._threads[topics.MOVIES] = 13
    assert topics.classify(11) == topics.TRANSPORT
    assert topics.classify(12) == topics.CALENDAR
    assert topics.classify(13) == topics.MOVIES
    assert topics.classify(None) == topics.GENERAL
    assert topics.classify(99) == topics.GENERAL
    assert topics.ready()


@pytest.mark.asyncio
async def test_missing_calendar_thread_falls_back_to_owner(monkeypatch) -> None:
    async def owner() -> int:
        return 5

    monkeypatch.setattr(topics, "get_owner_id", owner)
    monkeypatch.setattr(settings, "group_chat_id", -100)
    topics._threads[topics.TRANSPORT] = 11

    bot = FakeBot()
    await topics.send(bot, topics.CALENDAR, "задачи")
    assert bot.sent == [(5, "задачи", {})]


@pytest.mark.asyncio
async def test_send_with_group_uses_topic(monkeypatch) -> None:
    monkeypatch.setattr(settings, "group_chat_id", -100)
    topics._threads[topics.TRANSPORT] = 55
    bot = FakeBot()
    await topics.send(bot, topics.TRANSPORT, "рейс")
    assert bot.sent == [(-100, "рейс", {"message_thread_id": 55})]


@pytest.mark.asyncio
async def test_send_falls_back_to_owner_on_error(monkeypatch) -> None:
    async def owner() -> int:
        return 7

    monkeypatch.setattr(topics, "get_owner_id", owner)
    monkeypatch.setattr(settings, "group_chat_id", -100)

    class Broken(FakeBot):
        async def send_message(self, chat_id, text, **kwargs):
            if chat_id == -100:
                raise RuntimeError("no rights")
            await super().send_message(chat_id, text, **kwargs)

    bot = Broken()
    await topics.send(bot, topics.GENERAL, "текст")
    assert bot.sent == [(7, "текст", {})]


@pytest.mark.asyncio
async def test_stale_topic_falls_back_and_clears(monkeypatch) -> None:
    async def owner() -> int:
        return 9

    cleared: dict[str, str] = {}

    async def set_kv(key: str, value: str) -> None:
        cleared[key] = value

    monkeypatch.setattr(topics, "get_owner_id", owner)
    monkeypatch.setattr(topics.core_db, "set_kv", set_kv)
    monkeypatch.setattr(settings, "group_chat_id", -100)
    topics._threads[topics.TRANSPORT] = 55

    class BrokenTopic(FakeBot):
        async def send_message(self, chat_id, text, **kwargs):
            if chat_id == -100:
                raise TelegramBadRequest(
                    method=None, message="Bad Request: message thread not found"
                )
            await super().send_message(chat_id, text, **kwargs)

    bot = BrokenTopic()
    await topics.send(bot, topics.TRANSPORT, "рейс")

    assert bot.sent == [(9, "рейс", {})]
    assert cleared["topic:transport"] == ""
    assert topics.thread_id(topics.TRANSPORT) is None


@pytest.mark.asyncio
async def test_setup_creates_missing_topics(monkeypatch) -> None:
    monkeypatch.setattr(settings, "group_chat_id", -100)
    store: dict[str, str] = {}

    async def get_kv(key: str):
        return store.get(key)

    async def set_kv(key: str, value: str):
        store[key] = value

    monkeypatch.setattr(topics.core_db, "get_kv", get_kv)
    monkeypatch.setattr(topics.core_db, "set_kv", set_kv)

    bot = FakeBot()
    await topics.setup(bot)

    assert bot.topics == ["Транспорт", "Календарь", "Кино"]
    assert topics.thread_id(topics.TRANSPORT) == 11
    assert topics.thread_id(topics.CALENDAR) == 12
    assert topics.thread_id(topics.MOVIES) == 13
    assert store["topic:transport"] == "11"
    assert store["topic:calendar"] == "12"
    assert store["topic:movies"] == "13"


@pytest.mark.asyncio
async def test_setup_reuses_saved_topics(monkeypatch) -> None:
    monkeypatch.setattr(settings, "group_chat_id", -100)
    store = {"topic:transport": "77"}

    async def get_kv(key: str):
        return store.get(key)

    async def set_kv(key: str, value: str):
        store[key] = value

    monkeypatch.setattr(topics.core_db, "get_kv", get_kv)
    monkeypatch.setattr(topics.core_db, "set_kv", set_kv)

    bot = FakeBot()
    await topics.setup(bot)

    assert bot.topics == ["Календарь", "Кино"]
    assert topics.thread_id(topics.TRANSPORT) == 77
    assert topics.thread_id(topics.CALENDAR) == 11
    assert topics.thread_id(topics.MOVIES) == 12
