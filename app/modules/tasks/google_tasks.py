from __future__ import annotations

import logging
from datetime import date

import httpx

from app.core.config import settings
from app.core.http import post_json

log = logging.getLogger(__name__)


class GoogleTasksError(RuntimeError):
    """Ошибка Google Apps Script / Google Tasks."""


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
