from __future__ import annotations

from datetime import date, time

from app.modules.tasks.keyboards import (
    draft_kb,
    task_card_kb,
    task_edit_kb,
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


def test_tasks_menu_callbacks() -> None:
    callbacks = _callbacks(tasks_menu_kb())
    assert {"tasks:add", "tasks:today", "tasks:week", "menu:main"} <= callbacks


def test_draft_callbacks() -> None:
    callbacks = _callbacks(draft_kb())
    assert {"draft:save", "draft:edit", "draft:cancel"} <= callbacks


def test_task_keyboards_have_actions_and_short_callbacks() -> None:
    task = Task(
        id=123,
        user_id=1,
        event_id="e1",
        title="Очень длинное название задачи, которое надо обрезать",
        notes="",
        due_date=date(2026, 12, 9),
        due_time=time(15, 0),
        status="open",
    )
    for keyboard in (task_list_kb([task]), task_card_kb(123), task_edit_kb(123)):
        for row in keyboard.inline_keyboard:
            for button in row:
                if button.callback_data:
                    assert len(button.callback_data.encode("utf-8")) <= 64

    callbacks = _callbacks(task_list_kb([task]))
    assert {"task:done:123", "task:edit:123", "task:move:123", "task:del:123"} <= callbacks
