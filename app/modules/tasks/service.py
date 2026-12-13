from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta

from app.core import clock

from . import google_tasks, storage
from .models import (
    KIND_EVENT,
    KIND_TASK,
    REMOTE_CALENDAR,
    REMOTE_TASKS,
    Task,
    TaskDraft,
)

log = logging.getLogger(__name__)

_REMOTE_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})\s+(.+)$")

EVENT_SYNC_BACK_DAYS = 7
EVENT_SYNC_AHEAD_DAYS = 90
RETENTION_DAYS = 60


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


def _span(start: date, start_time: time, end: date, end_time: time) -> tuple[datetime, datetime]:
    begin = datetime.combine(start, start_time)
    finish = datetime.combine(end, end_time)
    if finish <= begin:
        finish = begin + timedelta(hours=1)
        return begin, finish
    return begin, finish


def task_span(task: Task) -> tuple[datetime, datetime] | None:
    if task.due_date is None:
        return None
    start_time = task.due_time or time(9, 0)
    end_time = task.end_time or start_time
    return _span(
        task.due_date,
        start_time,
        task.end_date or task.due_date,
        end_time,
    )


def draft_span(draft: TaskDraft) -> tuple[datetime, datetime] | None:
    if draft.due_date is None:
        return None
    start_time = draft.due_time or time(9, 0)
    end_time = draft.end_time or start_time
    return _span(
        draft.due_date,
        start_time,
        draft.end_date or draft.due_date,
        end_time,
    )


def task_duration(task: Task) -> timedelta:
    span = task_span(task)
    if span is None:
        return timedelta(hours=1)
    duration = span[1] - span[0]
    return duration if duration > timedelta(0) else timedelta(hours=1)


def _split_remote_event(item: dict) -> tuple[str, str, datetime, datetime] | None:
    raw_start = item.get("start")
    raw_end = item.get("end")
    if not raw_start or not raw_end:
        return None
    try:
        start = datetime.fromisoformat(str(raw_start))
        end = datetime.fromisoformat(str(raw_end))
    except ValueError:
        return None
    if end <= start:
        end = start + timedelta(hours=1)
    return (
        str(item.get("title") or "").strip() or "Мероприятие",
        str(item.get("description") or ""),
        start,
        end,
    )


async def create_from_draft(user_id: int, draft: TaskDraft) -> Task:
    if draft.is_event and draft.due_date is not None:
        return await _create_event(user_id, draft)
    return await _create_task(user_id, draft)


async def _create_task(user_id: int, draft: TaskDraft) -> Task:
    due_date = draft.due_date
    due_time = draft.due_time
    if due_time is not None and due_date is None:
        due_date = clock.today()

    remind_before = draft.remind_before if due_time is not None else 0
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
            remind_before,
            category=draft.category,
        )
    except Exception:
        try:
            await google_tasks.delete_task(remote_id)
        except Exception:
            log.exception("Не удалось откатить задачу %s", remote_id)
        raise


async def _create_event(user_id: int, draft: TaskDraft) -> Task:
    span = draft_span(draft)
    if span is None:
        return await _create_task(user_id, draft)
    start, end = span
    title = draft.title.strip() or "Мероприятие"
    if draft.recurrence:
        remote_id = await google_tasks.create_event(
            title,
            draft.notes,
            draft.category,
            start,
            end,
            draft.remind_before,
            recurrence=draft.recurrence,
        )
    else:
        remote_id = await google_tasks.create_event(
            title,
            draft.notes,
            draft.category,
            start,
            end,
            draft.remind_before,
        )
    try:
        return await storage.create_task(
            user_id,
            remote_id,
            title,
            draft.notes,
            start.date(),
            start.time(),
            draft.remind_before,
            kind=KIND_EVENT,
            category=draft.category,
            end_date=end.date(),
            end_time=end.time(),
            remote_kind=REMOTE_CALENDAR,
            recurrence=draft.recurrence,
        )
    except Exception:
        try:
            await google_tasks.delete_event(remote_id)
        except Exception:
            log.exception("Не удалось откатить событие %s", remote_id)
        raise


async def sync(user_id: int) -> None:
    await _sync_tasks(user_id)
    await _sync_events(user_id)


async def _sync_tasks(user_id: int) -> None:
    remote = await google_tasks.list_tasks()
    local = [
        task
        for task in await storage.list_tasks(user_id, status=None)
        if not task.is_event
    ]
    by_remote = {task.remote_id: task for task in local if task.remote_id}
    seen: set[str] = set()
    cutoff = clock.now() - timedelta(days=RETENTION_DAYS)

    for item in remote:
        remote_id = str(item.get("task_id") or item.get("id") or "")
        if not remote_id:
            continue
        seen.add(remote_id)

        title, due_time = parse_remote_title(str(item.get("title") or ""))
        notes = str(item.get("notes") or "")
        due_date = _parse_due(item.get("due"))
        status = "done" if str(item.get("status")) == "completed" else "open"

        completed = _parse_dt(item.get("completed"))
        if (
            status == "done"
            and completed is not None
            and completed < cutoff
            and remote_id not in by_remote
        ):
            continue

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

    for task in local:
        if task.remote_id or task.status != "open" or task.is_event:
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


async def _sync_events(user_id: int) -> None:
    today = clock.today()
    window_start = today - timedelta(days=EVENT_SYNC_BACK_DAYS)
    window_end = today + timedelta(days=EVENT_SYNC_AHEAD_DAYS)

    try:
        remote = await google_tasks.list_events(window_start, window_end)
    except google_tasks.GoogleTasksError as exc:
        log.warning("События не синхронизированы: %s", exc)
        return
    except Exception:
        log.exception("Не удалось получить события календаря")
        return

    local = [
        task
        for task in await storage.list_tasks(user_id, status=None)
        if task.is_event
    ]
    by_remote = {task.remote_id: task for task in local if task.remote_id}
    seen: set[str] = set()

    for item in remote:
        event_id = str(item.get("event_id") or item.get("id") or "")
        parsed = _split_remote_event(item)
        if not event_id or parsed is None:
            continue
        seen.add(event_id)

        title, description, start, end = parsed
        notes, category = google_tasks.parse_event_description(description)
        reminders = item.get("reminders") or []
        remind_before = int(reminders[0]) if reminders else 0

        task = by_remote.get(event_id)
        if task is None:
            await storage.create_task(
                user_id,
                event_id,
                title,
                notes,
                start.date(),
                start.time(),
                remind_before,
                kind=KIND_EVENT,
                category=category,
                end_date=end.date(),
                end_time=end.time(),
                remote_kind=REMOTE_CALENDAR,
            )
            continue

        if task.title != title:
            await storage.set_title(task.id, user_id, title)
        if task.notes != notes:
            await storage.set_notes(task.id, user_id, notes)
        if task.category != category:
            await storage.set_category(task.id, user_id, category)
        if task.remind_before != remind_before:
            await storage.set_remind_before(task.id, user_id, remind_before)
        if (task.due_date, task.due_time) != (start.date(), start.time()):
            await storage.set_due(task.id, user_id, start.date(), start.time())
        if (task.end_date, task.end_time) != (end.date(), end.time()):
            await storage.set_end(task.id, user_id, end.date(), end.time())

    for task in local:
        if not task.remote_id or task.remote_id in seen:
            continue
        ends = task.end_date or task.due_date
        if ends is None:
            continue
        if ends < window_start or ends > window_end:
            continue
        await storage.delete_task(task.id, user_id)


def _parse_dt(value: object) -> datetime | None:
    if not value:
        return None
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


async def get_task(task_id: int, user_id: int) -> Task | None:
    return await storage.get_task(task_id, user_id)


async def list_inbox(user_id: int) -> list[Task]:
    await sync(user_id)
    return await storage.list_tasks(user_id, undated=True, kind=KIND_TASK)


async def list_today(user_id: int) -> list[Task]:
    await sync(user_id)
    return await storage.list_day(user_id, clock.today())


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
    return await storage.list_tasks(
        user_id, status="done", kind=KIND_TASK, limit=20
    )


async def list_past(user_id: int) -> list[Task]:
    await sync(user_id)
    return await storage.list_past(user_id, days=RETENTION_DAYS)


async def close_task(task_id: int, user_id: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None or task.is_done or task.is_event:
        return task
    if task.remote_id:
        await google_tasks.close_task(task.remote_id)
    await storage.set_status(task_id, user_id, "done")
    return await storage.get_task(task_id, user_id)


async def reopen_task(task_id: int, user_id: int) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None or not task.is_done or task.is_event:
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
        if task.remote_kind == REMOTE_CALENDAR or task.is_event:
            await google_tasks.delete_event(task.remote_id)
        else:
            await google_tasks.delete_task(task.remote_id)
    return await storage.delete_task(task_id, user_id)


async def _push_event(
    task: Task,
    user_id: int,
    was_recurring: bool | None = None,
) -> None:
    span = task_span(task)
    if task.remote_id and span is not None:
        start, end = span
        if was_recurring is None:
            was_recurring = bool(task.recurrence)
        if task.recurrence or was_recurring:
            new_id = await google_tasks.update_event(
                task.remote_id,
                task.title,
                task.notes,
                task.category,
                start,
                end,
                task.remind_before,
                recurrence=task.recurrence,
                was_recurring=was_recurring,
            )
        else:
            new_id = await google_tasks.update_event(
                task.remote_id,
                task.title,
                task.notes,
                task.category,
                start,
                end,
                task.remind_before,
            )
        if new_id and new_id != task.remote_id:
            await storage.set_remote_id(task.id, user_id, new_id)


async def _push_task(task: Task) -> None:
    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            remote_title(task.title, task.due_time),
            task.notes,
            task.due_date,
        )


async def move_task(task_id: int, user_id: int, new_date: date) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if task.due_date == new_date:
        return task

    if task.is_event:
        delta = (new_date - (task.due_date or new_date)).days
        end_date = (task.end_date or task.due_date or new_date) + timedelta(days=delta)
        await storage.set_due(task_id, user_id, new_date, task.due_time)
        await storage.set_end(task_id, user_id, end_date, task.end_time)
        updated = await storage.get_task(task_id, user_id)
        if updated is not None:
            await _push_event(updated, user_id)
        return await storage.get_task(task_id, user_id)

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
    if task is None or task.is_event:
        return task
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
    await storage.set_title(task_id, user_id, title)
    updated = await storage.get_task(task_id, user_id)
    if updated is not None:
        await (_push_event(updated, user_id) if updated.is_event else _push_task(updated))
    return await storage.get_task(task_id, user_id)


async def edit_notes(task_id: int, user_id: int, notes: str) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await storage.set_notes(task_id, user_id, notes)
    updated = await storage.get_task(task_id, user_id)
    if updated is not None:
        await (_push_event(updated, user_id) if updated.is_event else _push_task(updated))
    return await storage.get_task(task_id, user_id)


async def edit_category(task_id: int, user_id: int, category: str) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await storage.set_category(task_id, user_id, category)
    updated = await storage.get_task(task_id, user_id)
    if updated is not None and updated.is_event:
        await _push_event(updated, user_id)
    return await storage.get_task(task_id, user_id)


async def edit_recurrence(
    task_id: int,
    user_id: int,
    recurrence: str,
) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None or not task.is_event:
        return task
    old_recurrence = task.recurrence
    await storage.set_recurrence(task_id, user_id, recurrence)
    updated = await storage.get_task(task_id, user_id)
    if updated is not None:
        await _push_event(
            updated,
            user_id,
            was_recurring=bool(old_recurrence),
        )
    return await storage.get_task(task_id, user_id)


async def edit_repeat_days(
    task_id: int,
    user_id: int,
    days: int,
) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    await storage.set_repeat_days(task_id, user_id, max(0, days))
    return await storage.get_task(task_id, user_id)


async def edit_end(
    task_id: int,
    user_id: int,
    end_date: date | None,
    end_time: time | None,
) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if not task.is_event:
        return task
    if end_date is None:
        return task
    start_time = task.due_time or time(9, 0)
    if end_time is None:
        end_time = start_time
    start = datetime.combine(task.due_date or clock.today(), start_time)
    end = datetime.combine(end_date, end_time)
    if end <= start:
        raise ValueError("Конец должен быть позже начала")
    await storage.set_end(task_id, user_id, end.date(), end.time())
    updated = await storage.get_task(task_id, user_id)
    if updated is not None:
        await _push_event(updated, user_id)
    return await storage.get_task(task_id, user_id)


async def edit_event_time(
    task_id: int,
    user_id: int,
    start_time: time,
    end_time: time,
) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None or not task.is_event:
        return task
    due_date = task.due_date or clock.today()
    end_date = task.end_date if task.end_date and task.end_date >= due_date else due_date
    start = datetime.combine(due_date, start_time)
    end = datetime.combine(end_date, end_time)
    if end <= start:
        raise ValueError("Конец должен быть позже начала")
    await storage.set_due(task_id, user_id, due_date, start_time)
    await storage.set_end(task_id, user_id, end.date(), end.time())
    updated = await storage.get_task(task_id, user_id)
    if updated is not None:
        await _push_event(updated, user_id)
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

    if task.is_event:
        if due_date is None:
            return task
        start_time = due_time if due_time is not None else (task.due_time or time(9, 0))
        start = datetime.combine(due_date, start_time)
        end = start + task_duration(task)
        await storage.set_due(task_id, user_id, start.date(), start.time())
        await storage.set_end(task_id, user_id, end.date(), end.time())
        updated = await storage.get_task(task_id, user_id)
        if updated is not None:
            await _push_event(updated, user_id)
        return await storage.get_task(task_id, user_id)

    if task.remote_id:
        await google_tasks.update_task(
            task.remote_id,
            remote_title(task.title, due_time),
            task.notes,
            due_date,
        )
    remind_before = task.remind_before
    if due_time is None:
        remind_before = 0
    elif task.due_time is None and remind_before == 0:
        remind_before = 10
    await storage.set_due(task_id, user_id, due_date, due_time)
    if remind_before != task.remind_before:
        await storage.set_remind_before(task_id, user_id, remind_before)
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
    updated = await storage.get_task(task_id, user_id)
    if updated is not None and updated.is_event:
        await _push_event(updated, user_id)
    return await storage.get_task(task_id, user_id)


async def edit_kind(task_id: int, user_id: int, kind: str) -> Task | None:
    task = await storage.get_task(task_id, user_id)
    if task is None:
        return None
    if kind not in {KIND_TASK, KIND_EVENT} or task.kind == kind:
        return task

    if kind == KIND_EVENT:
        due_date = task.due_date or clock.today()
        due_time = task.due_time or time(9, 0)
        end_date = task.end_date or due_date
        end_time = task.end_time or due_time
        start, end = _span(due_date, due_time, end_date, end_time)
        event_id = await google_tasks.create_event(
            task.title,
            task.notes,
            task.category,
            start,
            end,
            task.remind_before or 60,
        )
        if task.remote_id:
            await google_tasks.delete_task(task.remote_id)
        await storage.delete_task(task_id, user_id)
        return await storage.create_task(
            user_id,
            event_id,
            task.title,
            task.notes,
            start.date(),
            start.time(),
            task.remind_before,
            kind=KIND_EVENT,
            category=task.category,
            end_date=end.date(),
            end_time=end.time(),
            remote_kind=REMOTE_CALENDAR,
        )

    remote_id = await google_tasks.create_task(
        remote_title(task.title, task.due_time),
        task.notes,
        task.due_date,
    )
    if task.remote_id:
        await google_tasks.delete_event(task.remote_id)
    await storage.delete_task(task_id, user_id)
    return await storage.create_task(
        user_id,
        remote_id,
        task.title,
        task.notes,
        task.due_date,
        task.due_time,
        task.remind_before,
        category=task.category,
    )


async def reminder_tasks(user_id: int, now: datetime | None = None) -> list[Task]:
    now = now or clock.now()
    tasks = await storage.list_tasks(user_id, status="open", kind=KIND_TASK)
    result: list[Task] = []
    for task in tasks:
        if task.due_date is None or task.due_time is None or task.reminded_at:
            continue
        due_at = datetime.combine(task.due_date, task.due_time)
        remind_at = due_at - timedelta(minutes=task.remind_before)
        if remind_at <= now <= due_at + timedelta(hours=2):
            result.append(task)
    return result


async def cleanup(user_id: int) -> int:
    return await storage.cleanup(user_id, days=RETENTION_DAYS)


async def categories(user_id: int) -> list[str]:
    rows = await storage.list_tasks(user_id, status=None)
    seen = {task.category for task in rows if task.category}
    return sorted(seen)
