from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest
from aiogram.types import CallbackQuery, Chat, Message, User

from app.core import topic_guard, topics
from app.core.config import settings


@pytest.fixture(autouse=True)
def _setup(monkeypatch) -> None:
    topics.reset()
    topics._threads[topics.TRANSPORT] = 5
    topics._threads[topics.CALENDAR] = 6
    topics._threads[topics.MOVIES] = 7
    monkeypatch.setattr(settings, "group_chat_id", -100)


def _message(text: str = "", thread: int | None = None) -> Message:
    return Message(
        message_id=1,
        date=datetime.now(),
        chat=Chat(id=-100, type="supergroup"),
        text=text,
        message_thread_id=thread,
    )


def test_command_target_mapping() -> None:
    assert topic_guard.command_target("transport") == topics.TRANSPORT
    assert topic_guard.command_target("transport_bus") == topics.TRANSPORT
    assert topic_guard.command_target("tasks") == topics.CALENDAR
    assert topic_guard.command_target("tasks_inbox") == topics.CALENDAR
    assert topic_guard.command_target("start") is None


def test_callback_target_mapping() -> None:
    assert topic_guard.callback_target("transport:bus") == topics.TRANSPORT
    assert topic_guard.callback_target("cal:day:2026-12-10") == topics.TRANSPORT
    assert topic_guard.callback_target("tasks:main") == topics.CALENDAR
    assert topic_guard.callback_target("draft:save") == topics.CALENDAR
    assert topic_guard.callback_target("menu:main") is None


@pytest.mark.asyncio
async def test_transport_command_in_general_gets_hint(monkeypatch) -> None:
    answers: list[str] = []
    called: list[bool] = []

    async def fake_answer(self, text, **kwargs):
        answers.append(text)
        return SimpleNamespace(message_id=2)

    async def handler(event, data):
        called.append(True)

    monkeypatch.setattr(Message, "answer", fake_answer)

    result = await topic_guard.TopicGuardMiddleware()(
        handler, _message("/transport_search"), {}
    )

    assert result is None
    assert called == []
    assert answers and "Транспорт" in answers[0]


@pytest.mark.asyncio
async def test_transport_command_in_its_topic_passes(monkeypatch) -> None:
    called: list[bool] = []

    async def handler(event, data):
        called.append(True)

    middleware = topic_guard.TopicGuardMiddleware()
    await middleware(handler, _message("/transport_search", thread=5), {})
    assert called == [True]


@pytest.mark.asyncio
async def test_tasks_command_in_general_gets_hint(monkeypatch) -> None:
    answers: list[str] = []

    async def fake_answer(self, text, **kwargs):
        answers.append(text)
        return SimpleNamespace(message_id=2)

    async def handler(event, data):
        raise AssertionError("handler must not run")

    monkeypatch.setattr(Message, "answer", fake_answer)
    await topic_guard.TopicGuardMiddleware()(handler, _message("/tasks"), {})

    assert answers and "Календар" in answers[0]


@pytest.mark.asyncio
async def test_service_commands_are_allowed_anywhere(monkeypatch) -> None:
    called: list[str] = []

    async def handler(event, data):
        called.append(event.text)

    middleware = topic_guard.TopicGuardMiddleware()
    await middleware(handler, _message("/chatid"), {})
    await middleware(handler, _message("/start"), {})
    assert called == ["/chatid", "/start"]


@pytest.mark.asyncio
async def test_menu_in_group_is_redirected_to_dm(monkeypatch) -> None:
    answers: list[str] = []

    async def fake_answer(self, text, **kwargs):
        answers.append(text)
        return SimpleNamespace(message_id=2)

    async def handler(event, data):
        raise AssertionError("handler must not run")

    monkeypatch.setattr(Message, "answer", fake_answer)
    await topic_guard.TopicGuardMiddleware()(handler, _message("/menu"), {})

    assert answers and "личке" in answers[0]


@pytest.mark.asyncio
async def test_callback_in_wrong_topic_is_blocked(monkeypatch) -> None:
    alerts: list[str | None] = []

    async def fake_answer(self, text=None, **kwargs):
        alerts.append(text)
        return True

    async def handler(event, data):
        raise AssertionError("handler must not run")

    monkeypatch.setattr(CallbackQuery, "answer", fake_answer)

    callback = CallbackQuery(
        id="1",
        from_user=User(id=1, is_bot=False, first_name="Test"),
        chat_instance="test",
        data="tasks:main",
        message=_message("", thread=5),
    )
    await topic_guard.TopicGuardMiddleware()(handler, callback, {})

    assert alerts == ["Это в другой теме"]


@pytest.mark.asyncio
async def test_search_text_in_general_gets_hint(monkeypatch) -> None:
    answers: list[str] = []

    async def fake_answer(self, text, **kwargs):
        answers.append(text)
        return SimpleNamespace(message_id=2)

    async def handler(event, data):
        raise AssertionError("handler must not run")

    monkeypatch.setattr(Message, "answer", fake_answer)
    await topic_guard.TopicGuardMiddleware()(handler, _message("🔎 Поиск"), {})

    assert answers and "Транспорт" in answers[0]
