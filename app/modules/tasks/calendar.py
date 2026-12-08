from __future__ import annotations

import logging
from datetime import date, time

import httpx

from app.core.config import settings

log = logging.getLogger(__name__)


class CalendarError(RuntimeError):
    """Ошибка Google Apps Script / календаря."""


async def _call(action: str, **payload) -> dict:
    if not settings.tasks_webapp_url or not settings.tasks_webapp_secret:
        raise CalendarError(
            "Календарь не настроен: добавь TASKS_WEBAPP_URL и TASKS_WEBAPP_SECRET"
        )

    body = {
        "secret": settings.tasks_webapp_secret,
        "action": action,
        **payload,
    }
    try:
        async with httpx.AsyncClient(timeout=45, follow_redirects=True) as client:
            response = await client.post(settings.tasks_webapp_url, json=body)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        log.warning("Apps Script %s: HTTP %s", action, exc.response.status_code)
        raise CalendarError("Google Calendar вернул ошибку") from exc
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("Apps Script %s: %s", action, exc)
        raise CalendarError("Не удалось связаться с Google Calendar") from exc

    if not isinstance(data, dict) or not data.get("ok"):
        error = data.get("error") if isinstance(data, dict) else None
        raise CalendarError(str(error or "Google Calendar отклонил запрос"))
    return data


async def create_event(
    title: str,
    notes: str,
    due_date: date,
    due_time: time | None,
) -> str:
    data = await _call(
        "create",
        task={
            "title": title,
            "notes": notes,
            "date": due_date.isoformat(),
            "time": due_time.strftime("%H:%M") if due_time else None,
        },
    )
    event_id = str(data.get("event_id") or "")
    if not event_id:
        raise CalendarError("Google Calendar не вернул ID события")
    return event_id


async def update_event(
    event_id: str,
    title: str,
    notes: str,
    due_date: date,
    due_time: time | None,
) -> None:
    await _call(
        "update",
        event_id=event_id,
        task={
            "title": title,
            "notes": notes,
            "date": due_date.isoformat(),
            "time": due_time.strftime("%H:%M") if due_time else None,
        },
    )


async def close_event(event_id: str) -> None:
    await _call("close", event_id=event_id)


async def delete_event(event_id: str) -> None:
    await _call("delete", event_id=event_id)


async def ping() -> dict:
    return await _call("ping")
