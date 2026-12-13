from __future__ import annotations

import logging
from datetime import date, datetime

import httpx

from app.core.config import settings
from app.core.http import post_json

log = logging.getLogger(__name__)


class GoogleTasksError(RuntimeError):
    """Ошибка Google Apps Script / Google Tasks / Google Calendar."""


async def _call(action: str, **payload) -> dict:
    if not settings.tasks_webapp_url or not settings.tasks_webapp_secret:
        raise GoogleTasksError(
            "Google Tasks не настроен: добавь TASKS_WEBAPP_URL и TASKS_WEBAPP_SECRET"
        )

    body = {
        "secret": settings.tasks_webapp_secret,
        "action": action,
        **payload,
    }
    try:
        response = await post_json(settings.tasks_webapp_url, json=body, timeout=45)
        data = response.json()
    except httpx.HTTPStatusError as exc:
        log.warning("Apps Script %s: HTTP %s", action, exc.response.status_code)
        raise GoogleTasksError("Google Tasks вернул ошибку") from exc
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Apps Script %s: %s", action, exc)
        raise GoogleTasksError("Не удалось связаться с Google Tasks") from exc

    if not isinstance(data, dict) or not data.get("ok"):
        error = data.get("error") if isinstance(data, dict) else None
        raise GoogleTasksError(str(error or "Google Tasks отклонил запрос"))
    return data


async def create_task(title: str, notes: str, due_date: date | None) -> str:
    data = await _call(
        "create",
        task={
            "title": title,
            "notes": notes,
            "date": due_date.isoformat() if due_date else None,
        },
    )
    task_id = str(data.get("task_id") or "")
    if not task_id:
        raise GoogleTasksError("Google Tasks не вернул ID задачи")
    return task_id


async def update_task(
    task_id: str,
    title: str,
    notes: str,
    due_date: date | None,
) -> None:
    await _call(
        "update",
        task_id=task_id,
        task={
            "title": title,
            "notes": notes,
            "date": due_date.isoformat() if due_date else None,
        },
    )


async def close_task(task_id: str) -> None:
    await _call("close", task_id=task_id)


async def reopen_task(task_id: str) -> None:
    await _call("reopen", task_id=task_id)


async def delete_task(task_id: str) -> None:
    await _call("delete", task_id=task_id)


async def list_tasks() -> list[dict]:
    data = await _call("list")
    tasks = data.get("tasks", [])
    return tasks if isinstance(tasks, list) else []


async def ping() -> dict:
    return await _call("ping")


def event_description(notes: str, category: str) -> str:
    text = (notes or "").strip()
    tag = f"#{category}" if category else ""
    if tag and text:
        return f"{tag}\n{text}"
    return tag or text


def parse_event_description(value: str) -> tuple[str, str]:
    text = (value or "").replace("\r\n", "\n").strip()
    if not text:
        return "", ""
    first, _, rest = text.partition("\n")
    if first.startswith("#") and len(first) > 1:
        return rest.strip(), first[1:].strip().lower()
    return text, ""


async def create_event(
    title: str,
    notes: str,
    category: str,
    start: datetime,
    end: datetime,
    remind_before: int,
    recurrence: str = "",
) -> str:
    data = await _call(
        "event_create",
        event={
            "title": title,
            "notes": notes,
            "category": category,
            "start": start.strftime("%Y-%m-%dT%H:%M"),
            "end": end.strftime("%Y-%m-%dT%H:%M"),
            "remind_before": remind_before,
            "recurrence": recurrence,
        },
    )
    event_id = str(data.get("event_id") or "")
    if not event_id:
        raise GoogleTasksError("Google Calendar не вернул ID события")
    return event_id


async def update_event(
    event_id: str,
    title: str,
    notes: str,
    category: str,
    start: datetime,
    end: datetime,
    remind_before: int,
    recurrence: str = "",
    was_recurring: bool = False,
) -> str:
    data = await _call(
        "event_update",
        event_id=event_id,
        was_recurring=was_recurring,
        event={
            "title": title,
            "notes": notes,
            "category": category,
            "start": start.strftime("%Y-%m-%dT%H:%M"),
            "end": end.strftime("%Y-%m-%dT%H:%M"),
            "remind_before": remind_before,
            "recurrence": recurrence,
        },
    )
    return str(data.get("event_id") or event_id)


async def delete_event(event_id: str) -> None:
    await _call("event_delete", event_id=event_id)


async def list_events(start: date, end: date) -> list[dict]:
    data = await _call(
        "event_list",
        start=start.isoformat(),
        end=end.isoformat(),
    )
    events = data.get("events", [])
    return events if isinstance(events, list) else []
