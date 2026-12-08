from __future__ import annotations

from datetime import date, time

import pytest

from app.core import db
from app.modules.tasks import storage


@pytest.mark.asyncio
async def test_tasks_storage_lifecycle(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    task = await storage.create_task(
        1,
        "remote-1",
        "Созвон",
        "с врачом",
        date(2026, 12, 9),
        time(15, 0),
        10,
    )
    assert task.id > 0
    assert task.remote_id == "remote-1"
    assert task.due_time == time(15, 0)
    assert task.remind_before == 10

    tasks = await storage.list_tasks(1, on_date=date(2026, 12, 9))
    assert len(tasks) == 1
    assert tasks[0].title == "Созвон"

    await storage.set_status(task.id, 1, "done")
    assert await storage.list_tasks(1, on_date=date(2026, 12, 9)) == []

    done = await storage.list_tasks(1, status="done")
    assert len(done) == 1
    assert done[0].is_done

    await storage.set_status(task.id, 1, "open")
    await storage.set_due(task.id, 1, date(2026, 12, 10), None)
    moved = await storage.get_task(task.id, 1)
    assert moved is not None
    assert moved.due_date == date(2026, 12, 10)
    assert moved.due_time is None

    assert await storage.delete_task(task.id, 1)
    assert await storage.get_task(task.id, 1) is None


@pytest.mark.asyncio
async def test_inbox_tasks_and_count(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    task = await storage.create_task(1, "remote-inbox", "Купить хлеб", "", None, None)
    assert task.is_inbox
    assert await storage.count_inbox(1) == 1

    inbox = await storage.list_tasks(1, undated=True)
    assert len(inbox) == 1
    assert inbox[0].title == "Купить хлеб"

    await storage.set_status(task.id, 1, "done")
    assert await storage.count_inbox(1) == 0


@pytest.mark.asyncio
async def test_migrates_calendar_schema(tmp_path, monkeypatch) -> None:
    import aiosqlite

    path = tmp_path / "bot.db"
    async with aiosqlite.connect(path) as old:
        await old.executescript(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event_id TEXT NOT NULL,
                title TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                due_date TEXT NOT NULL,
                due_time TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            INSERT INTO tasks(
                user_id, event_id, title, notes, due_date, due_time,
                status, created_at, updated_at
            ) VALUES (1, 'event-1', 'Старая', 'заметка', '2026-12-09', '15:00', 'open', 1, 1);
            """
        )
        await old.commit()

    monkeypatch.setattr(db, "DB_PATH", path)
    await storage.init_db()

    tasks = await storage.list_tasks(1, status=None)
    assert len(tasks) == 1
    assert tasks[0].remote_id == ""
    assert tasks[0].due_date == date(2026, 12, 9)
    assert tasks[0].due_time == time(15, 0)
    assert tasks[0].remind_before == 10
