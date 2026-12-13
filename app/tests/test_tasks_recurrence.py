from __future__ import annotations

from datetime import date, time

import pytest

from app.core import db, topic_guard, topics
from app.modules.tasks import google_tasks, hosting, service, storage
from app.modules.tasks.formatting import (
    format_task_card,
    recurrence_label,
)
from app.modules.tasks.keyboards import edit_kb, recurrence_kb
from app.modules.tasks.models import KIND_EVENT, REMOTE_CALENDAR


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_recurrence_labels() -> None:
    assert recurrence_label("") == "нет"
    assert recurrence_label("daily") == "ежедневно"
    assert recurrence_label("weekly") == "еженедельно"
    assert recurrence_label("monthly") == "ежемесячно"
    assert recurrence_label("yearly") == "ежегодно"
    assert recurrence_label("every:4") == "каждые 4 дн"


def test_recurrence_keyboard_and_edit_menu() -> None:
    assert "draft:repeat:daily" in _callbacks(recurrence_kb())
    task_callbacks = _callbacks(recurrence_kb(task_id=7, view="today"))
    assert "task:repeat:weekly:7:today" in task_callbacks
    assert "task:field:repeat:7:today" in _callbacks(
        edit_kb(7, "today", is_event=True, has_time=True)
    )


def test_card_shows_recurrence_and_repeat_days() -> None:
    from app.modules.tasks.models import Task

    event = Task(
        id=1,
        user_id=1,
        remote_id="e1",
        title="Встреча",
        notes="",
        due_date=date(2026, 12, 10),
        due_time=time(10, 0),
        remind_before=60,
        reminded_at=None,
        status="open",
        kind=KIND_EVENT,
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
        remote_kind=REMOTE_CALENDAR,
        recurrence="every:4",
    )
    assert "🔁 Повтор: каждые 4 дн" in format_task_card(event)

    recurring_task = Task(
        id=2,
        user_id=1,
        remote_id="r1",
        title="Продлить сервер",
        notes="",
        due_date=date(2026, 12, 17),
        due_time=None,
        remind_before=0,
        reminded_at=None,
        status="open",
        repeat_days=4,
    )
    assert "🔁 Каждые 4 дн" in format_task_card(recurring_task)


@pytest.mark.asyncio
async def test_edit_recurrence_pushes_series(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    calls: dict[str, object] = {}

    async def update_event(*args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs
        return args[0]

    monkeypatch.setattr(google_tasks, "update_event", update_event)

    event = await storage.create_task(
        1,
        "e1",
        "Встреча",
        "",
        date(2026, 12, 10),
        time(10, 0),
        60,
        kind=KIND_EVENT,
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
        remote_kind=REMOTE_CALENDAR,
        recurrence="daily",
    )
    updated = await service.edit_recurrence(event.id, 1, "weekly")

    assert updated is not None and updated.recurrence == "weekly"
    assert calls["kwargs"]["recurrence"] == "weekly"
    assert calls["kwargs"]["was_recurring"] is True


@pytest.mark.asyncio
async def test_hosting_advance_moves_due_date(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    task = await storage.create_task(
        1,
        "r1",
        hosting.TITLE,
        hosting.notes(),
        date(2026, 12, 17),
        None,
        0,
        repeat_days=4,
    )

    async def get_kv(key):
        if key == hosting.KV_TASK:
            return str(task.id)
        return None

    async def set_kv(key, value):
        return None

    async def update_task(*args, **kwargs):
        return None

    monkeypatch.setattr(hosting.core_db, "get_kv", get_kv)
    monkeypatch.setattr(hosting.core_db, "set_kv", set_kv)
    monkeypatch.setattr(google_tasks, "update_task", update_task)

    advanced = await hosting.advance(1, 1)
    assert advanced is not None
    assert advanced.due_date == date(2026, 12, 18)


def test_hosting_command_targets_calendar() -> None:
    assert topic_guard.command_target("hosting") == topics.CALENDAR
