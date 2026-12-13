from __future__ import annotations

import time
from datetime import date, time as dt_time
from typing import Any

from app.core import clock, db as core_db

from .models import KIND_TASK, REMOTE_TASKS, Task

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    remote_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    due_date TEXT,
    due_time TEXT,
    remind_before INTEGER NOT NULL DEFAULT 10,
    reminded_at REAL,
    status TEXT NOT NULL DEFAULT 'open',
    kind TEXT NOT NULL DEFAULT 'task',
    category TEXT NOT NULL DEFAULT '',
    end_date TEXT,
    end_time TEXT,
    remote_kind TEXT NOT NULL DEFAULT 'tasks',
    recurrence TEXT NOT NULL DEFAULT '',
    repeat_days INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_due
    ON tasks(user_id, due_date, status);
CREATE INDEX IF NOT EXISTS idx_tasks_remote
    ON tasks(remote_id);
"""

_MIGRATE = """
DROP TABLE IF EXISTS tasks_v2;
CREATE TABLE tasks_v2 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    remote_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    due_date TEXT,
    due_time TEXT,
    remind_before INTEGER NOT NULL DEFAULT 10,
    reminded_at REAL,
    status TEXT NOT NULL DEFAULT 'open',
    kind TEXT NOT NULL DEFAULT 'task',
    category TEXT NOT NULL DEFAULT '',
    end_date TEXT,
    end_time TEXT,
    remote_kind TEXT NOT NULL DEFAULT 'tasks',
    recurrence TEXT NOT NULL DEFAULT '',
    repeat_days INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
INSERT INTO tasks_v2(
    user_id, remote_id, title, notes, due_date, due_time,
    remind_before, reminded_at, status, created_at, updated_at
)
SELECT
    user_id, '', title, notes, due_date, due_time,
    10, NULL, status, created_at, updated_at
FROM tasks;
DROP TABLE tasks;
ALTER TABLE tasks_v2 RENAME TO tasks;
"""

_EXTRA_COLUMNS = {
    "kind": "TEXT NOT NULL DEFAULT 'task'",
    "category": "TEXT NOT NULL DEFAULT ''",
    "end_date": "TEXT",
    "end_time": "TEXT",
    "remote_kind": "TEXT NOT NULL DEFAULT 'tasks'",
    "recurrence": "TEXT NOT NULL DEFAULT ''",
    "repeat_days": "INTEGER NOT NULL DEFAULT 0",
}

_UPDATABLE = {
    "title",
    "notes",
    "due_date",
    "due_time",
    "status",
    "remote_id",
    "remind_before",
    "reminded_at",
    "kind",
    "category",
    "end_date",
    "end_time",
    "remote_kind",
    "recurrence",
    "repeat_days",
}


def _row_to_task(row: Any) -> Task:
    due_time = row["due_time"]
    end_time = row["end_time"]
    return Task(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        remote_id=str(row["remote_id"] or ""),
        title=str(row["title"]),
        notes=str(row["notes"] or ""),
        due_date=date.fromisoformat(str(row["due_date"])) if row["due_date"] else None,
        due_time=dt_time.fromisoformat(str(due_time)) if due_time else None,
        remind_before=(
            int(row["remind_before"]) if row["remind_before"] is not None else 10
        ),
        reminded_at=float(row["reminded_at"]) if row["reminded_at"] is not None else None,
        status=str(row["status"]),
        kind=str(row["kind"] or KIND_TASK),
        category=str(row["category"] or ""),
        end_date=date.fromisoformat(str(row["end_date"])) if row["end_date"] else None,
        end_time=dt_time.fromisoformat(str(end_time)) if end_time else None,
        remote_kind=str(row["remote_kind"] or REMOTE_TASKS),
        recurrence=str(row["recurrence"] or ""),
        repeat_days=int(row["repeat_days"] or 0),
        created_at=float(row["created_at"]) if row["created_at"] is not None else None,
        updated_at=float(row["updated_at"]) if row["updated_at"] is not None else None,
    )


async def init_db() -> None:
    db = await core_db.connect()
    try:
        cursor = await db.execute("PRAGMA table_info(tasks)")
        columns = {str(row["name"]) for row in await cursor.fetchall()}
        if columns and "event_id" in columns:
            await db.executescript(_MIGRATE)
            columns = set(_EXTRA_COLUMNS) | {"user_id", "remote_id", "title", "notes"}
        await db.executescript(SCHEMA)

        cursor = await db.execute("PRAGMA table_info(tasks)")
        existing = {str(row["name"]) for row in await cursor.fetchall()}
        for name, definition in _EXTRA_COLUMNS.items():
            if name not in existing:
                await db.execute(
                    f"ALTER TABLE tasks ADD COLUMN {name} {definition}"
                )
        await db.commit()
    finally:
        await db.close()


async def create_task(
    user_id: int,
    remote_id: str,
    title: str,
    notes: str,
    due_date: date | None,
    due_time: dt_time | None,
    remind_before: int = 10,
    *,
    kind: str = KIND_TASK,
    category: str = "",
    end_date: date | None = None,
    end_time: dt_time | None = None,
    remote_kind: str = REMOTE_TASKS,
    recurrence: str = "",
    repeat_days: int = 0,
) -> Task:
    now = time.time()
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            """
            INSERT INTO tasks(
                user_id, remote_id, title, notes, due_date, due_time,
                remind_before, reminded_at, status, kind, category,
                end_date, end_time, remote_kind, recurrence, repeat_days,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                remote_id,
                title,
                notes,
                due_date.isoformat() if due_date else None,
                due_time.strftime("%H:%M") if due_time else None,
                remind_before,
                kind,
                category,
                end_date.isoformat() if end_date else None,
                end_time.strftime("%H:%M") if end_time else None,
                remote_kind,
                recurrence,
                repeat_days,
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


async def get_by_remote(remote_id: str, user_id: int) -> Task | None:
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            "SELECT * FROM tasks WHERE remote_id = ? AND user_id = ?",
            (remote_id, user_id),
        )
        row = await cursor.fetchone()
        return _row_to_task(row) if row else None
    finally:
        await db.close()


async def list_tasks(
    user_id: int,
    *,
    undated: bool = False,
    on_date: date | None = None,
    start: date | None = None,
    end: date | None = None,
    status: str | None = "open",
    kind: str | None = None,
    limit: int | None = None,
) -> list[Task]:
    clauses = ["user_id = ?"]
    params: list[Any] = [user_id]

    if undated:
        clauses.append("due_date IS NULL")
    elif on_date is not None:
        clauses.append("due_date = ?")
        params.append(on_date.isoformat())
    else:
        if start is not None:
            clauses.append("COALESCE(end_date, due_date) >= ?")
            params.append(start.isoformat())
        if end is not None:
            clauses.append("due_date <= ?")
            params.append(end.isoformat())

    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if kind is not None:
        clauses.append("kind = ?")
        params.append(kind)

    if status == "done":
        order = "updated_at DESC"
    else:
        order = "due_date IS NULL, due_date, due_time IS NULL, due_time, id"

    query = "SELECT * FROM tasks WHERE " + " AND ".join(clauses) + " ORDER BY " + order
    if limit is not None:
        query += " LIMIT ?"
        params.append(limit)

    db = await core_db.connect()
    try:
        cursor = await db.execute(query, params)
        return [_row_to_task(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


async def list_day(user_id: int, on_date: date) -> list[Task]:
    day = on_date.isoformat()
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            """
            SELECT * FROM tasks
            WHERE user_id = ? AND status = 'open' AND due_date IS NOT NULL
              AND due_date <= ?
              AND (kind = 'task' OR COALESCE(end_date, due_date) >= ?)
            ORDER BY due_date, due_time IS NULL, due_time, id
            """,
            (user_id, day, day),
        )
        return [_row_to_task(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


async def list_past(user_id: int, *, days: int = 60, limit: int = 30) -> list[Task]:
    cutoff = date.fromordinal(clock.today().toordinal() - days).isoformat()
    today = clock.today().isoformat()
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            """
            SELECT * FROM tasks
            WHERE user_id = ? AND kind = 'event'
              AND COALESCE(end_date, due_date) IS NOT NULL
              AND COALESCE(end_date, due_date) < ?
              AND COALESCE(end_date, due_date) >= ?
            ORDER BY COALESCE(end_date, due_date) DESC, due_time DESC, id DESC
            LIMIT ?
            """,
            (user_id, today, cutoff, limit),
        )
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


async def set_category(task_id: int, user_id: int, category: str) -> None:
    await _update_field(task_id, user_id, "category", category)


async def set_kind(task_id: int, user_id: int, kind: str) -> None:
    await _update_field(task_id, user_id, "kind", kind)


async def set_remote_kind(task_id: int, user_id: int, remote_kind: str) -> None:
    await _update_field(task_id, user_id, "remote_kind", remote_kind)


async def set_recurrence(task_id: int, user_id: int, recurrence: str) -> None:
    await _update_field(task_id, user_id, "recurrence", recurrence)


async def set_repeat_days(task_id: int, user_id: int, days: int) -> None:
    await _update_field(task_id, user_id, "repeat_days", days)


async def set_remote_id(task_id: int, user_id: int, remote_id: str) -> None:
    await _update_field(task_id, user_id, "remote_id", remote_id)


async def set_due(
    task_id: int,
    user_id: int,
    due_date: date | None,
    due_time: dt_time | None,
) -> None:
    db = await core_db.connect()
    try:
        await db.execute(
            "UPDATE tasks SET due_date = ?, due_time = ?, reminded_at = NULL, "
            "updated_at = ? WHERE id = ? AND user_id = ?",
            (
                due_date.isoformat() if due_date else None,
                due_time.strftime("%H:%M") if due_time else None,
                time.time(),
                task_id,
                user_id,
            ),
        )
        await db.commit()
    finally:
        await db.close()


async def set_end(
    task_id: int,
    user_id: int,
    end_date: date | None,
    end_time: dt_time | None,
) -> None:
    db = await core_db.connect()
    try:
        await db.execute(
            "UPDATE tasks SET end_date = ?, end_time = ?, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (
                end_date.isoformat() if end_date else None,
                end_time.strftime("%H:%M") if end_time else None,
                time.time(),
                task_id,
                user_id,
            ),
        )
        await db.commit()
    finally:
        await db.close()


async def set_status(task_id: int, user_id: int, status: str) -> None:
    db = await core_db.connect()
    try:
        await db.execute(
            "UPDATE tasks SET status = ?, reminded_at = CASE WHEN ? = 'open' "
            "THEN NULL ELSE reminded_at END, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (status, status, time.time(), task_id, user_id),
        )
        await db.commit()
    finally:
        await db.close()


async def set_remind_before(task_id: int, user_id: int, minutes: int) -> None:
    db = await core_db.connect()
    try:
        await db.execute(
            "UPDATE tasks SET remind_before = ?, reminded_at = NULL, updated_at = ? "
            "WHERE id = ? AND user_id = ?",
            (minutes, time.time(), task_id, user_id),
        )
        await db.commit()
    finally:
        await db.close()


async def mark_reminded(task_id: int, user_id: int) -> None:
    await _update_field(task_id, user_id, "reminded_at", time.time())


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


async def count_inbox(user_id: int) -> int:
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM tasks "
            "WHERE user_id = ? AND status = 'open' AND due_date IS NULL "
            "AND kind = 'task'",
            (user_id,),
        )
        row = await cursor.fetchone()
        return int(row["n"]) if row else 0
    finally:
        await db.close()


async def cleanup(user_id: int, *, days: int = 60) -> int:
    """Удаляет локальные записи старше срока. Google не трогает."""
    cutoff_ts = time.time() - days * 86400
    cutoff = date.fromordinal(clock.today().toordinal() - days).isoformat()
    db = await core_db.connect()
    try:
        cursor = await db.execute(
            """
            DELETE FROM tasks
            WHERE user_id = ?
              AND (
                (kind = 'task' AND status = 'done' AND updated_at < ?)
                OR (
                    kind = 'event'
                    AND COALESCE(end_date, due_date) IS NOT NULL
                    AND COALESCE(end_date, due_date) < ?
                )
              )
            """,
            (user_id, cutoff_ts, cutoff),
        )
        await db.commit()
        return int(cursor.rowcount or 0)
    finally:
        await db.close()
