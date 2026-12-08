from __future__ import annotations

from datetime import date, time

import pytest

from app.core import db
from app.modules.tasks import calendar, service, storage
from app.modules.tasks.models import TaskDraft


@pytest.mark.asyncio
async def test_tasks_service_flow(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    calls: dict[str, object] = {}

    async def create_event(title, notes, due_date, due_time):
        calls["create"] = (title, notes, due_date, due_time)
        return "event-1"

    async def update_event(event_id, title, notes, due_date, due_time):
        calls["update"] = (event_id, title, notes, due_date, due_time)

    async def close_event(event_id):
        calls["close"] = event_id

    async def delete_event(event_id):
        calls["delete"] = event_id

    monkeypatch.setattr(calendar, "create_event", create_event)
    monkeypatch.setattr(calendar, "update_event", update_event)
    monkeypatch.setattr(calendar, "close_event", close_event)
    monkeypatch.setattr(calendar, "delete_event", delete_event)

    draft = TaskDraft(
        title="Созвон",
        due_date=date(2026, 12, 9),
        due_time=time(15, 0),
        notes="с врачом",
    )
    task = await service.create_from_draft(1, draft)
    assert task.event_id == "event-1"
    assert calls["create"] == (
        "Созвон",
        "с врачом",
        date(2026, 12, 9),
        time(15, 0),
    )

    closed = await service.close_task(task.id, 1)
    assert closed is not None and closed.is_done
    assert calls["close"] == "event-1"

    moved = await service.move_task(task.id, 1, date(2026, 12, 10))
    assert moved is not None
    assert moved.due_date == date(2026, 12, 10)
    assert calls["update"] == (
        "event-1",
        "Созвон",
        "с врачом",
        date(2026, 12, 10),
        time(15, 0),
    )

    edited = await service.edit_title(task.id, 1, "Созвон с врачом")
    assert edited is not None
    assert edited.title == "Созвон с врачом"

    assert await service.delete_task(task.id, 1)
    assert calls["delete"] == "event-1"
    assert await storage.get_task(task.id, 1) is None
