from __future__ import annotations

from datetime import date, time

import pytest

from app.core import db
from app.modules.tasks import google_tasks, service, storage
from app.modules.tasks.formatting import split_text
from app.modules.tasks.keyboards import draft_edit_kb, edit_kb
from app.modules.tasks.models import TaskDraft


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_split_text_respects_limit() -> None:
    text = "слово " * 2000
    chunks = split_text(text, limit=1000)
    assert len(chunks) > 1
    assert all(len(chunk) <= 1000 for chunk in chunks)
    assert " ".join(chunks).split() == text.split()
    assert split_text("   ") == []


def test_reminder_hidden_without_time() -> None:
    assert "task:field:reminder:1:today" not in _callbacks(
        edit_kb(1, "today", has_time=False)
    )
    assert "task:field:reminder:1:today" in _callbacks(
        edit_kb(1, "today", has_time=True)
    )
    assert "draft:field:reminder" not in _callbacks(
        draft_edit_kb(has_time=False)
    )
    assert "draft:field:reminder" in _callbacks(draft_edit_kb(has_time=True))


@pytest.mark.asyncio
async def test_task_without_time_has_no_reminder(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    async def create_task(title, notes, due_date):
        return "r1"

    monkeypatch.setattr(google_tasks, "create_task", create_task)

    task = await service.create_from_draft(1, TaskDraft(title="Купить хлеб"))
    assert task.due_time is None
    assert task.remind_before == 0


@pytest.mark.asyncio
async def test_reminder_appears_with_time_and_resets(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    async def update_task(*args, **kwargs):
        return None

    monkeypatch.setattr(google_tasks, "update_task", update_task)

    task = await storage.create_task(1, "r1", "Позвонить", "", None, None, 0)
    with_time = await service.edit_due(
        task.id, 1, date.today(), time(10, 0)
    )
    assert with_time is not None
    assert with_time.remind_before == 10

    without_time = await service.edit_due(
        task.id, 1, date.today(), None
    )
    assert without_time is not None
    assert without_time.remind_before == 0


@pytest.mark.asyncio
async def test_event_time_range_keeps_reminder(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    async def update_event(*args, **kwargs):
        return None

    monkeypatch.setattr(google_tasks, "update_event", update_event)

    from app.modules.tasks.models import KIND_EVENT

    event = await storage.create_task(
        1,
        "e1",
        "Встреча",
        "",
        date.today(),
        time(10, 0),
        60,
        kind=KIND_EVENT,
        end_date=date.today(),
        end_time=time(12, 0),
    )
    edited = await service.edit_event_time(event.id, 1, time(9, 0), time(11, 0))
    assert edited is not None
    assert edited.remind_before == 60
