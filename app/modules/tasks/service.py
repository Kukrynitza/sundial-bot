from __future__ import annotations

import logging
from datetime import date, time, timedelta

from app.core import clock

from . import calendar, storage
from .models import Task, TaskDraft

log = logging.getLogger(__name__)


def resolve_due(draft: TaskDraft) -> tuple[date, time | None]:
    return draft.due_date or clock.today(), draft.due_time


async def create_from_draft(user_id: int, draft: TaskDraft) -> Task:
    due_date, due_time = resolve_due(draft)
    event_id = await calendar.create_event(
        draft.title,
        draft.notes,
        due_date,
        due_time,
    )
    try:
        return await storage.create_task(
            user_id,
            event_id,
            draft.title,
            draft.notes,
            due_date,
            due_time,
        )
    except Exception:
        try:
            await calendar.delete_event(event_id)
        except Exception:
            log.exception("Не удалось откатить событие %s", event_id)
        raise


async def get_task(task_id: int, user_id: int) -> Task | None:
    return await storage.get_task(task_id, user_id)


async def list_day(user_id: int, on_date: date | None = None) -> list[Task]:
    target = on_date or clock.today()
    return await storage.list_tasks(user_id, end=target)


async def list_week(user_id: int) -> list[Task]:
    today = clock.today()
    return await storage.list_tasks(
        user_id,
        start=today,
        end=today + timedelta(days=6),
    )


async def close_task(task_id: int, user_id: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None or task.is_done:
        return task
    await calendar.close_event(task.event_id)
    await storage.mark_done(task_id, user_id)
    return await storage.get_task(task_id, user_id)


async def move_task(task_id: int, user_id: int, new_date: date) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await calendar.update_event(
        task.event_id,
        task.title,
        task.notes,
        new_date,
        task.due_time,
    )
    await storage.set_due(task_id, user_id, new_date, task.due_time)
    return await storage.get_task(task_id, user_id)


async def move_to_tomorrow(task_id: int, user_id: int) -> Task | None:
    return await move_task(task_id, user_id, clock.today() + timedelta(days=1))


async def delete_task(task_id: int, user_id: int) -> bool:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return False
    await calendar.delete_event(task.event_id)
    return await storage.delete_task(task_id, user_id)


async def edit_title(task_id: int, user_id: int, title: str) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await calendar.update_event(
        task.event_id,
        title,
        task.notes,
        task.due_date,
        task.due_time,
    )
    await storage.set_title(task_id, user_id, title)
    return await storage.get_task(task_id, user_id)


async def edit_notes(task_id: int, user_id: int, notes: str) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await calendar.update_event(
        task.event_id,
        task.title,
        notes,
        task.due_date,
        task.due_time,
    )
    await storage.set_notes(task_id, user_id, notes)
    return await storage.get_task(task_id, user_id)


async def edit_due(
    task_id: int,
    user_id: int,
    due_date: date,
    due_time: time | None,
) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await calendar.update_event(
        task.event_id,
        task.title,
        task.notes,
        due_date,
        due_time,
    )
    await storage.set_due(task_id, user_id, due_date, due_time)
    return await storage.get_task(task_id, user_id)
