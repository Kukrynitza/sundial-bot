from __future__ import annotations

from datetime import date, time

from app.modules.tasks.keyboards import (
    batch_kb,
    draft_kb,
    edit_kb,
    reminder_kb,
    reschedule_kb,
    task_card_kb,
    task_list_kb,
    tasks_menu_kb,
)
from app.modules.tasks.models import Task


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def _task(**kwargs) -> Task:
    data = {
        "id": 123,
        "user_id": 1,
        "remote_id": "r1",
        "title": "Очень длинное название задачи, которое надо обрезать",
        "notes": "",
        "due_date": date(2026, 12, 9),
        "due_time": time(15, 0),
        "remind_before": 10,
        "reminded_at": None,
        "status": "open",
    }
    data.update(kwargs)
    return Task(**data)


def test_tasks_menu_callbacks() -> None:
    callbacks = _callbacks(tasks_menu_kb())
    assert {
        "tasks:add",
        "tasks:inbox",
        "tasks:today",
        "tasks:week",
        "tasks:done",
        "menu:main",
    } <= callbacks


def test_list_has_quick_done_and_card() -> None:
    callbacks = _callbacks(task_list_kb([_task()], "today"))
    assert {"task:done:123:today", "task:card:123:today"} <= callbacks

    with_batch = _callbacks(task_list_kb([_task()], "today", with_batch=True))
    assert {"tasks:close_all:today", "tasks:move_all:today"} <= with_batch


def test_card_reschedule_edit_reminder_callbacks() -> None:
    assert "task:done:123:today" in _callbacks(task_card_kb(123, "today", False))
    assert "task:reopen:123:today" in _callbacks(task_card_kb(123, "today", True))

    assert "task:resched:123:today:plus1" in _callbacks(reschedule_kb(123, "today"))
    assert "task:field:title:123:today" in _callbacks(edit_kb(123, "today"))
    assert "task:remind:123:today:10" in _callbacks(reminder_kb(123, "today"))
    assert "tasks:close_all:today" in _callbacks(batch_kb("today"))


def test_task_screens_have_tasks_shortcut() -> None:
    keyboards = [
        task_list_kb([_task()], "today"),
        task_card_kb(123, "today", False),
        reschedule_kb(123, "today"),
        edit_kb(123, "today"),
        reminder_kb(123, "today"),
        batch_kb("today"),
    ]
    for keyboard in keyboards:
        assert "tasks:main" in _callbacks(keyboard)


def test_draft_callbacks() -> None:
    assert {"draft:save", "draft:edit", "draft:cancel"} <= _callbacks(draft_kb())


def test_callbacks_fit_telegram_limit() -> None:
    keyboards = [
        task_list_kb([_task()], "today", with_batch=True),
        task_card_kb(123, "today", False),
        reschedule_kb(123, "today"),
        edit_kb(123, "today"),
        reminder_kb(123, "today"),
        batch_kb("today"),
    ]
    for keyboard in keyboards:
        for row in keyboard.inline_keyboard:
            for button in row:
                if button.callback_data:
                    assert len(button.callback_data.encode("utf-8")) <= 64
