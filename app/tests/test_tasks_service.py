from __future__ import annotations

from datetime import date, time

import pytest

from app.core import db
from app.modules.tasks import google_tasks, service, storage
from app.modules.tasks.models import TaskDraft


@pytest.fixture(autouse=True)
def _no_network_calendar(monkeypatch):
    async def list_events(start, end):
        return []

    monkeypatch.setattr(google_tasks, "list_events", list_events)


@pytest.mark.asyncio
async def test_tasks_service_flow(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    calls: dict[str, object] = {}

    async def create_task(title, notes, due_date):
        calls["create"] = (title, notes, due_date)
        return "remote-1"

    async def update_task(task_id, title, notes, due_date):
        calls["update"] = (task_id, title, notes, due_date)

    async def close_task(task_id):
        calls["close"] = task_id

    async def reopen_task(task_id):
        calls["reopen"] = task_id

    async def delete_task(task_id):
        calls["delete"] = task_id

    async def list_tasks():
        return []

    monkeypatch.setattr(google_tasks, "create_task", create_task)
    monkeypatch.setattr(google_tasks, "update_task", update_task)
    monkeypatch.setattr(google_tasks, "close_task", close_task)
    monkeypatch.setattr(google_tasks, "reopen_task", reopen_task)
    monkeypatch.setattr(google_tasks, "delete_task", delete_task)
    monkeypatch.setattr(google_tasks, "list_tasks", list_tasks)

    draft = TaskDraft(
        title="Созвон",
        due_date=date(2026, 12, 9),
        due_time=time(15, 0),
        notes="с врачом",
        remind_before=10,
    )
    task = await service.create_from_draft(1, draft)
    assert task.remote_id == "remote-1"
    assert calls["create"] == ("15:00 Созвон", "с врачом", date(2026, 12, 9))

    closed = await service.close_task(task.id, 1)
    assert closed is not None and closed.is_done
    assert calls["close"] == "remote-1"

    reopened = await service.reopen_task(task.id, 1)
    assert reopened is not None and not reopened.is_done
    assert calls["reopen"] == "remote-1"

    moved = await service.move_task(task.id, 1, date(2026, 12, 10))
    assert moved is not None
    assert moved.due_date == date(2026, 12, 10)
    assert calls["update"] == (
        "remote-1",
        "15:00 Созвон",
        "с врачом",
        date(2026, 12, 10),
    )

    edited = await service.edit_title(task.id, 1, "Созвон с врачом")
    assert edited is not None
    assert edited.title == "Созвон с врачом"
    assert calls["update"] == (
        "remote-1",
        "15:00 Созвон с врачом",
        "с врачом",
        date(2026, 12, 10),
    )

    no_date = await service.unschedule_task(task.id, 1)
    assert no_date is not None and no_date.due_date is None
    assert calls["update"] == ("remote-1", "Созвон с врачом", "с врачом", None)

    assert await service.delete_task(task.id, 1)
    assert calls["delete"] == "remote-1"


@pytest.mark.asyncio
async def test_tasks_sync_from_google(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    remote = [
        {
            "task_id": "r1",
            "title": "15:00 Созвон",
            "notes": "заметки",
            "due": "2026-12-09T00:00:00.000Z",
            "status": "needsAction",
        }
    ]

    async def list_tasks():
        return remote

    async def create_task(title, notes, due_date):
        return "r-new"

    monkeypatch.setattr(google_tasks, "list_tasks", list_tasks)
    monkeypatch.setattr(google_tasks, "create_task", create_task)

    await service.sync(1)
    tasks = await storage.list_tasks(1, status=None)
    assert len(tasks) == 1
    assert tasks[0].remote_id == "r1"
    assert tasks[0].title == "Созвон"
    assert tasks[0].due_time == time(15, 0)

    remote[0]["status"] = "completed"
    remote[0]["title"] = "Созвон"
    await service.sync(1)
    tasks = await storage.list_tasks(1, status=None)
    assert tasks[0].is_done
    assert tasks[0].due_time is None

    remote.clear()
    remote.append(
        {
            "task_id": "r2",
            "title": "Купить хлеб",
            "notes": "",
            "due": None,
            "status": "needsAction",
        }
    )
    await service.sync(1)
    tasks = await storage.list_tasks(1, status=None)
    assert len(tasks) == 1
    assert tasks[0].remote_id == "r2"
    assert tasks[0].is_inbox


@pytest.mark.asyncio
async def test_sync_uploads_legacy_local_tasks(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    task = await storage.create_task(
        1, "", "Старая задача", "", date(2026, 12, 9), time(10, 0)
    )

    async def list_tasks():
        return []

    async def create_task(title, notes, due_date):
        return "r-legacy"

    monkeypatch.setattr(google_tasks, "list_tasks", list_tasks)
    monkeypatch.setattr(google_tasks, "create_task", create_task)

    await service.sync(1)
    updated = await storage.get_task(task.id, 1)
    assert updated is not None
    assert updated.remote_id == "r-legacy"
