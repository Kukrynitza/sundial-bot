from __future__ import annotations

import html
from datetime import date

from app.core import clock
from app.core.dates import format_due_ru

from .models import Task, TaskDraft


def _esc(value: object) -> str:
    return html.escape(str(value or ""))


def format_draft(draft: TaskDraft) -> str:
    if draft.due_date:
        when = format_due_ru(draft.due_date, draft.due_time)
    else:
        when = "сегодня (дата не указана)"
    lines = [
        "🎤 <b>Новая задача</b>",
        "",
        f"<b>{_esc(draft.title)}</b>",
        f"📅 {_esc(when)}",
    ]
    if draft.notes:
        lines.append(f"📝 {_esc(draft.notes)}")
    return "\n".join(lines)


def format_task_card(task: Task) -> str:
    icon = "✅" if task.is_done else "📌"
    lines = [
        f"{icon} <b>{_esc(task.title)}</b>",
        f"📅 {_esc(format_due_ru(task.due_date, task.due_time))}",
    ]
    if task.notes:
        lines.append(f"📝 {_esc(task.notes)}")
    return "\n".join(lines)


def format_task_list(
    tasks: list[Task],
    *,
    title: str,
    empty: str = "Задач нет.",
) -> str:
    lines = [f"📋 <b>{_esc(title)}</b>"]
    if not tasks:
        lines.extend(["", _esc(empty)])
        return "\n".join(lines)

    lines.append("")
    today = clock.today()
    for task in tasks:
        time_part = task.due_time.strftime("%H:%M") if task.due_time else ""
        if task.due_date < today:
            when = f"⚠️ {task.due_date:%d.%m}"
            if time_part:
                when += f" {time_part}"
        elif task.due_date == today:
            when = time_part or "—"
        else:
            when = f"{task.due_date:%d.%m}"
            if time_part:
                when += f" {time_part}"
        lines.append(f"• <b>{when}</b> — {_esc(task.title)}")
    return "\n".join(lines)


def format_day_title(on_date: date) -> str:
    return f"Задачи на {on_date.day}.{on_date.month:02d}"


def task_button_label(task: Task, limit: int = 36) -> str:
    prefix = "✅" if task.is_done else "📌"
    when = task.due_time.strftime("%H:%M") if task.due_time else ""
    label = f"{prefix} {when} {task.title}".strip()
    if len(label) > limit:
        label = label[: limit - 1] + "…"
    return label
