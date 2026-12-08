from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta

from app.core import clock

from . import google_tasks, storage
from .models import Task, TaskDraft

log = logging.getLogger(__name__)

_REMOTE_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})\s+(.+)$")


def remote_title(title: str, due_time: time | None) -> str:
    if due_time is not None:
        return f"{due_time:%H:%M} {title}".strip()
    return title.strip()


def parse_remote_title(value: str) -> tuple[str, time | None]:
    text = (value or "").strip()
    match = _REMOTE_TIME_RE.match(text)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return match.group(3).strip(), time(hour, minute)
    return text, None


def _parse_due(value: object) -> date | None:
    if not value:
        return None
    text = str(value)
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


async def create_from_draft(user_id: int, draft: TaskDraft) -> Task:
    due_date = draft.due_date
    due_time = draft.due_time
    if due_time is not None and due_date is None:
        due_date = clock.today()

    title = draft.title.strip() or "Задача"
    remote_id = await google_tasks.create_task(
        remote_title(title, due_time),
        draft.notes,
        due_date,
    )
    try:
        return await storage.create_task(
            user_id,
            remote_id,
            title,
            draft.notes,
            due_date,
            due_time,
            draft.remind_before,
        )
    except Exception:
        try:
            await google_tasks.delete_task(remote_id)
        except Exception:
            log.exception("Не удалось откатить задачу %s", remote_id)
        raise


async def sync(user_id: int) -> None:
    remote = await google_tasks.list_tasks()
    local = await storage.list_tasks(user_id, status=None)
    by_remote = {task.remote_id: task for task in local if task.remote_id}
    seen: set[str] = set()

    for item in remote:
        remote_id = str(item.get("task_id") or item.get("id") or "")
        if not remote_id:
            continue
        seen.add(remote_id)

        title, due_time = parse_remote_title(str(item.get("title") or ""))
        notes = str(item.get("notes") or "")
        due_date = _parse_due(item.get("due"))
        status = "done" if str(item.get("status")) == "completed" else "open"

        task = by_remote.get(remote_id)
        if task is None:
            task = await storage.create_task(
                user_id, remote_id, title, notes, due_date, due_time
            )
            if status == "done":
                await storage.set_status(task.id, user_id, "done")
            continue

        if task.title != title:
            await storage.set_title(task.id, user_id, title)
        if task.notes != notes:
            await storage.set_notes(task.id, user_id, notes)
        if task.due_date != due_date or task.due_time != due_time:
            await storage.set_due(task.id, user_id, due_date, due_time)
        if task.status != status:
            await storage.set_status(task.id, user_id, status)

    for task in local:
        if task.remote_id and task.remote_id not in seen:
            await storage.delete_task(task.id, user_id)

    # Старые задачи из календарной версии: remote_id пустой.
    for task in local:
        if task.remote_id or task.status != "open":
            continue
        try:
            remote_id = await google_tasks.create_task(
                remote_title(task.title, task.due_time),
                task.notes,
                task.due_date,
            )
            await storage.set_remote_id(task.id, user_id, remote_id)
        except Exception:
            log.exception("Не удалось перенести задачу %s в Google Tasks", task.id)


async def get_task(task_id: int, user_id: int) -> Task | None:
    return await storage.get_task(task_id, user_id)


async def list_inbox(user_id: int) -> list[Task]:
    await sync(user_id)
    return await storage.list_tasks(user_id, undated=True)


async def list_today(user_id: int) -> list[Task]:
    await sync(user_id)
    return await storage.list_tasks(user_id, end=clock.today())


async def list_upcoming(user_id: int) -> list[Task]:
    await sync(user_id)
    today = clock.today()
    return await storage.list_tasks(
        user_id,
        start=today + timedelta(days=1),
        end=today + timedelta(days=7),
    )


async def list_done(user_id: int) -> list[Task]:
    await sync(user_id)
    return await storage.list_tasks(user_id, status="done", limit=20)


async def close_task(task_id: int, user_id: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None or task.is_done:
        return task
    if task.remote_id:
        await google_tasks.close_task(task.remote_id)
    await storage.set_status(task_id, user_id, "done")
    return await storage.get_task(task_id, user_id)


async def reopen_task(task_id: int, user_id: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None or not task.is_done:
        return task
    if task.remote_id:
        await google_tasks.reopen_task(task.remote_id)
    await storage.set_status(task_id, user_id, "open")
    return await storage.get_task(task_id, user_id)


async def delete_task(task_id: int, user_id: int) -> bool:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return False
    if task.remote_id:
        await google_tasks.delete_task(task.remote_id)
    return await storage.delete_task(task_id, user_id)


async def move_task(task_id: int, user_id: int, new_date: date) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if task.due_date == new_date:
        return task
    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            remote_title(task.title, task.due_time),
            task.notes,
            new_date,
        )
    await storage.set_due(task_id, user_id, new_date, task.due_time)
    return await storage.get_task(task_id, user_id)


async def move_to_tomorrow(task_id: int, user_id: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    tomorrow = clock.today() + timedelta(days=1)
    if task.due_date == tomorrow:
        return task
    return await move_task(task_id, user_id, tomorrow)


async def shift_task(task_id: int, user_id: int, days: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    base = task.due_date or clock.today()
    return await move_task(task_id, user_id, base + timedelta(days=days))


async def unschedule_task(task_id: int, user_id: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            task.title,
            task.notes,
            None,
        )
    await storage.set_due(task_id, user_id, None, None)
    return await storage.get_task(task_id, user_id)


async def edit_title(task_id: int, user_id: int, title: str) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            remote_title(title, task.due_time),
            task.notes,
            task.due_date,
        )
    await storage.set_title(task_id, user_id, title)
    return await storage.get_task(task_id, user_id)


async def edit_notes(task_id: int, user_id: int, notes: str) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            remote_title(task.title, task.due_time),
            notes,
            task.due_date,
        )
    await storage.set_notes(task_id, user_id, notes)
    return await storage.get_task(task_id, user_id)


async def edit_due(
    task_id: int,
    user_id: int,
    due_date: date | None,
    due_time: time | None,
) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if due_time is not None and due_date is None:
        due_date = clock.today()
    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            remote_title(task.title, due_time),
            task.notes,
            due_date,
        )
    await storage.set_due(task_id, user_id, due_date, due_time)
    return await storage.get_task(task_id, user_id)


async def edit_remind_before(
    task_id: int,
    user_id: int,
    minutes: int,
) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await storage.set_remind_before(task_id, user_id, minutes)
    return await storage.get_task(task_id, user_id)


async def reminder_tasks(user_id: int, now: datetime | None = None) -> list[Task]:
    now = now or clock.now()
    tasks = await storage.list_tasks(user_id, status="open")
    result: list[Task] = []
    for task in tasks:
        if task.due_date is None or task.due_time is None or task.reminded_at:
            continue
        due_at = datetime.combine(task.due_date, task.due_time)
        remind_at = due_at - timedelta(minutes=task.remind_before)
        if remind_at <= now <= due_at + timedelta(hours=2):
            result.append(task)
    return result
