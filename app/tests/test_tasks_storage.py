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
        "event-1",
        "Созвон",
        "с врачом",
        date(2026, 12, 9),
        time(15, 0),
    )
    assert task.id > 0
    assert task.event_id == "event-1"
    assert task.due_time == time(15, 0)

    tasks = await storage.list_tasks(1, on_date=date(2026, 12, 9))
    assert len(tasks) == 1
    assert tasks[0].title == "Созвон"

    await storage.mark_done(task.id, 1)
    assert await storage.list_tasks(1, on_date=date(2026, 12, 9)) == []

    done = await storage.list_tasks(1, on_date=date(2026, 12, 9), status="done")
    assert len(done) == 1
    assert done[0].is_done

    await storage.mark_open(task.id, 1)
    await storage.set_due(task.id, 1, date(2026, 12, 10), None)
    moved = await storage.get_task(task.id, 1)
    assert moved is not None
    assert moved.due_date == date(2026, 12, 10)
    assert moved.due_time is None

    assert await storage.delete_task(task.id, 1)
    assert await storage.get_task(task.id, 1) is None
