from __future__ import annotations

from datetime import date, time

import pytest

from app.core import clock
from app.modules.tasks.keyboards import draft_kb
from app.modules.tasks.models import KIND_EVENT, TaskDraft
from app.modules.tasks.router import _field_text_from_voice, _merge_rewrite


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_draft_has_rewrite_button() -> None:
    assert "draft:rewrite" in _callbacks(draft_kb())


def test_merge_preserves_category_and_reminder() -> None:
    old = TaskDraft(
        title="Старое",
        due_date=date(2026, 12, 10),
        due_time=time(10, 0),
        remind_before=60,
        category="работа",
    )
    new = TaskDraft(
        title="Новое",
        due_date=date(2026, 12, 11),
        due_time=time(12, 0),
        remind_before=10,
    )
    merged = _merge_rewrite(old, new)
    assert merged.category == "работа"
    assert merged.remind_before == 60


def test_merge_resets_reminder_without_time() -> None:
    old = TaskDraft(
        title="Старое",
        due_date=date(2026, 12, 10),
        due_time=time(10, 0),
        remind_before=60,
        category="дом",
        recurrence="daily",
    )
    new = TaskDraft(title="Новое")
    merged = _merge_rewrite(old, new)
    assert merged.category == "дом"
    assert merged.remind_before == 0
    assert merged.recurrence == "daily"


@pytest.mark.asyncio
async def test_voice_field_title_and_notes() -> None:
    assert await _field_text_from_voice("title", " Позвонить врачу ") == (
        "Позвонить врачу"
    )
    assert await _field_text_from_voice("notes", "взять полис") == "взять полис"


@pytest.mark.asyncio
async def test_voice_field_date_and_time() -> None:
    today = clock.today()
    assert (
        await _field_text_from_voice("date", "завтра")
        == date.fromordinal(today.toordinal() + 1).isoformat()
    )
    assert await _field_text_from_voice("time", "с 14 до 16") == "14:00–16:00"
    assert await _field_text_from_voice("time", "15:30") == "15:30"
    assert await _field_text_from_voice("time", "без времени") == "-"


@pytest.mark.asyncio
async def test_voice_field_end_does_not_read_date_as_time() -> None:
    assert await _field_text_from_voice("end", "18:00") == "18:00"
    assert await _field_text_from_voice("end", "12.12 18:00") == "12.12 18:00"


def test_rewrite_keeps_event_kind() -> None:
    old = TaskDraft(
        title="Встреча",
        due_date=date(2026, 12, 10),
        due_time=time(10, 0),
        kind=KIND_EVENT,
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
        remind_before=60,
    )
    new = TaskDraft(
        title="Встреча 2",
        due_date=date(2026, 12, 10),
        due_time=time(14, 0),
        kind=KIND_EVENT,
        end_date=date(2026, 12, 10),
        end_time=time(16, 0),
    )
    merged = _merge_rewrite(old, new)
    assert merged.kind == KIND_EVENT
    assert merged.end_time == time(16, 0)
