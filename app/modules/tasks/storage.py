from __future__ import annotations

import time
from datetime import date, time as dt_time
from typing import Any

from app.core import clock, db as core_db

from .models import Task

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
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

CREATE INDEX IF NOT EXISTS idx_tasks_due
    ON tasks(user_id, due_date, status);
"""

_UPDATABLE = {"title", "notes", "due_date", "due_time", "status", "event_id"}


def _row_to_task(row: Any) -> Task:
    due_time = row["due_time"]
    return Task(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        event_id=str(row["event_id"]),
        title=str(row["title"]),
        notes=str(row["notes"] or ""),
        due_date=date.fromisoformat(str(row["due_date"])),
        due_time=dt_time.fromisoformat(str(due_time)) if due_time else None,
        status=str(row["status"]),
        created_at=clock.now(),
        updated_at=clock.now(),
    )


async def init_db() -> None:
    db = await core_db.connect()
    try:
        await db.executescript(SCHEMA)
        await db.commit()
    finally:
        await db.close()


async def create_task(
    user_id: int,
    event_id: str,
    title: str,
    notes: str,
    due_date: date,
    due_time: dt_time | None,
) -> Task:
    now = time.time()
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            """
            INSERT INTO tasks(
                user_id, event_id, title, notes, due_date, due_time,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)
            """,
            (
                user_id,
                event_id,
                title,
                notes,
                due_date.isoformat(),
                due_time.strftime("%H:%M") if due_time else None,
                now,
                now,
            ),
        )
        await db.commit()
        task_id = int(cursor.lastrowid)
    finally:
        await db.close()
    task = await get_task(task_id, user_id)
    if task is None:
        raise RuntimeError("Не удалось сохранить задачу")
    return task


async def get_task(task_id: int, user_id: int | None = None) -> Task | None:
    db = await core_db.connect()
    try:
        if user_id is None:
            cursor = await db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
        else:
            cursor = await db.execute(
                "SELECT * FROM tasks WHERE id = ? AND user_id = ?",
                (task_id, user_id),
            )
        row = await cursor.fetchone()
        return _row_to_task(row) if row else None
    finally:
        await db.close()


async def list_tasks(
    user_id: int,
    *,
    on_date: date | None = None,
    start: date | None = None,
    end: date | None = None,
    status: str | None = "open",
) -> list[Task]:
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]

    if on_date is not None:
        clauses.append("due_date = ?")
        params.append(on_date.isoformat())
    else:
        if start is not None:
            clauses.append("due_date >= ?")
            params.append(start.isoformat())
        if end is not None:
            clauses.append("due_date <= ?")
            params.append(end.isoformat())

    if status is not None:
        clauses.append("status = ?")
        params.append(status)

    query = (
        "SELECT * FROM tasks WHERE "
        + " AND ".join(clauses)
        + " ORDER BY due_date, due_time IS NULL, due_time, id"
    )
    db = await core_db.connect()
    try:
        cursor = await db.execute(query, params)
        return [_row_to_task(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


async def _update_field(task_id: int, user_id: int, field: str, value: Any) -> None:
    if field not in _UPDATABLE:
        raise ValueError(f"Нельзя обновить поле {field}")
    db = await core_db.connect()
    try:
        await db.execute(
            f"UPDATE tasks SET {field} = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (value, time.time(), task_id, user_id),
        )
        await db.commit()
    finally:
        await db.close()


async def set_title(task_id: int, user_id: int, title: str) -> None:
    await _update_field(task_id, user_id, "title", title)


async def set_notes(task_id: int, user_id: int, notes: str) -> None:
    await _update_field(task_id, user_id, "notes", notes)


async def set_due(
    task_id: int,
    user_id: int,
    due_date: date,
    due_time: dt_time | None,
) -> None:
    db = await core_db.connect()
    try:
        await db.execute(
            "UPDATE tasks SET due_date = ?, due_time = ?, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (
                due_date.isoformat(),
                due_time.strftime("%H:%M") if due_time else None,
                time.time(),
                task_id,
                user_id,
            ),
        )
        await db.commit()
    finally:
        await db.close()


async def mark_done(task_id: int, user_id: int) -> None:
    await _update_field(task_id, user_id, "status", "done")


async def mark_open(task_id: int, user_id: int) -> None:
    await _update_field(task_id, user_id, "status", "open")


async def set_event_id(task_id: int, user_id: int, event_id: str) -> None:
    await _update_field(task_id, user_id, "event_id", event_id)


async def delete_task(task_id: int, user_id: int) -> bool:
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            "DELETE FROM tasks WHERE id = ? AND user_id = ?",
            (task_id, user_id),
        )
        await db.commit()
        return bool(cursor.rowcount)
    finally:
        await db.close()
