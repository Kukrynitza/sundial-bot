from __future__ import annotations

from datetime import date, time

from app.modules.tasks.formatting import (
    format_draft,
    format_reminder,
    format_task_card,
    format_task_list,
)
from app.modules.tasks.models import Task, TaskDraft


def _task(**kwargs) -> Task:
    data = {
        "id": 1,
        "user_id": 1,
        "remote_id": "r1",
        "title": "Созвон",
        "notes": "с врачом",
        "due_date": date(2026, 12, 9),
        "due_time": time(15, 0),
        "remind_before": 10,
        "reminded_at": None,
        "status": "open",
    }
    data.update(kwargs)
    return Task(**data)


def test_format_draft_with_date_and_time() -> None:
    text = format_draft(
        TaskDraft(
            title="Созвон",
            due_date=date(2026, 12, 9),
            due_time=time(15, 0),
            notes="с врачом",
            remind_before=10,
        )
    )
    assert "Созвон" in text
    assert "9 декабря" in text
    assert "15:00" in text
    assert "с врачом" in text
    assert "10 мин" in text


def test_format_draft_without_date_is_inbox() -> None:
    text = format_draft(TaskDraft(title="Купить хлеб"))
    assert "Входящие" in text


def test_format_task_card_and_list() -> None:
    task = _task()
    card = format_task_card(task)
    assert "📌" in card
    assert "Созвон" in card

    listing = format_task_list([task], title="Задачи на сегодня")
    assert "Задачи на сегодня" in listing
    assert "15:00" in listing
    assert "Созвон" in listing


def test_format_done_task() -> None:
    task = _task(status="done")
    assert "✅" in format_task_card(task)


def test_format_list_marks_overdue_and_future_dates() -> None:
    overdue = _task(id=2, due_date=date(2026, 12, 1), due_time=None)
    future = _task(id=3, due_date=date(2026, 12, 10), due_time=time(9, 30))
    text = format_task_list([overdue, future], title="Задачи")
    assert "⚠️ 01.12" in text
    assert "10.12 09:30" in text


def test_format_reminder() -> None:
    text = format_reminder(_task())
    assert "Напоминание" in text
    assert "15:00" in text
