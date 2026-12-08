from __future__ import annotations

import base64
import json
import logging
import re

import httpx

from app.core import clock
from app.core.config import settings

from .models import TaskDraft
from .parsing import draft_from_json

log = logging.getLogger(__name__)

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class AiError(RuntimeError):
    """Ошибка распознавания или извлечения задачи."""


def _prompt(extra_text: str = "") -> str:
    now = clock.now()
    today = now.date().isoformat()
    current = now.strftime("%Y-%m-%d %H:%M")
    lines = [
        "Ты превращаешь текст или голосовое сообщение в одну задачу.",
        "Верни строго JSON без markdown:",
        '{"title": "...", "date": "YYYY-MM-DD" | null, "time": "HH:MM" | null, "notes": "..."}',
        "Правила:",
        "- title — короткое действие без даты и времени.",
        "- date — дата в Europe/Minsk; если не указана — null.",
        "- time — время в 24 часах; если не указано — null.",
        "- notes — детали, место, комментарии; иначе пустая строка.",
        "- Не добавляй ничего, кроме JSON.",
        f"Сегодня: {today}, текущее время: {current} (Europe/Minsk).",
    ]
    if extra_text:
        lines.extend(["", "Текст:", extra_text])
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            raise AiError("Модель вернула не JSON")
        try:
            data = json.loads(raw[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AiError("Не удалось разобрать JSON от модели") from exc
    if not isinstance(data, dict):
        raise AiError("Модель вернула не объект")
    return data


async def _request(parts: list[dict]) -> TaskDraft:
    if not settings.gemini_api_key:
        raise AiError("Gemini не настроен: добавь GEMINI_API_KEY")

    url = f"{API_BASE}/{settings.gemini_model}:generateContent"
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }
    headers = {
        "x-goog-api-key": settings.gemini_api_key,
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 429:
            raise AiError("Лимит Gemini исчерпан, попробуй позже") from exc
        if status in {400, 403}:
            raise AiError("Gemini отклонил запрос: проверь ключ и модель") from exc
        raise AiError(f"Gemini вернул ошибку {status}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise AiError("Gemini временно недоступен") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise AiError("Gemini не вернул ответ")

    parts_out = candidates[0].get("content", {}).get("parts", [])
    text = "".join(
        str(part.get("text", ""))
        for part in parts_out
        if isinstance(part, dict) and part.get("text")
    )
    if not text:
        raise AiError("Gemini вернул пустой ответ")

    parsed = _extract_json(text)
    draft = draft_from_json(parsed)
    if not draft.title:
        draft.title = "Задача"
    return draft


async def extract_from_text(text: str) -> TaskDraft:
    clean = " ".join(text.split())
    if not clean:
        raise AiError("Пустой текст")
    return await _request([{"text": _prompt(clean)}])


async def extract_from_audio(audio: bytes, mime_type: str = "audio/ogg") -> TaskDraft:
    if not audio:
        raise AiError("Пустое аудио")
    encoded = base64.b64encode(audio).decode("ascii")
    return await _request(
        [
            {"text": _prompt()},
            {
                "inline_data": {
                    "mime_type": mime_type,
                    "data": encoded,
                }
            },
        ]
    )
