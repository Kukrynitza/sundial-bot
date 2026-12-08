from __future__ import annotations

import html
from datetime import date

from app.core import clock
from app.core.dates import format_due_ru

from .models import Task, TaskDraft


def _esc(value: object) -> str:
    return html.escape(str(value or ""))


def format_draft(draft: TaskDraft) -> str:
    if draft.due_date is None:
        when = "📥 Без даты (Входящие)"
    else:
        when = "📅 " + format_due_ru(draft.due_date, draft.due_time)
    lines = [
        "🎤 <b>Новая задача</b>",
        "",
        f"<b>{_esc(draft.title)}</b>",
        when,
    ]
    if draft.notes:
        lines.append(f"📝 {_esc(draft.notes)}")
    if draft.due_date is not None and draft.due_time is not None and draft.remind_before > 0:
        lines.append(f"⏰ Напомнить за {draft.remind_before} мин")
    return "\n".join(lines)


def format_task_card(task: Task) -> str:
    icon = "✅" if task.is_done else "📌"
    if task.due_date is None:
        when = "📥 Без даты (Входящие)"
    else:
        when = "📅 " + format_due_ru(task.due_date, task.due_time)
    lines = [
        f"{icon} <b>{_esc(task.title)}</b>",
        when,
    ]
    if task.notes:
        lines.append(f"📝 {_esc(task.notes)}")
    if task.due_date is not None and task.due_time is not None and task.remind_before > 0 and not task.is_done:
        lines.append(f"⏰ Напомнить за {task.remind_before} мин")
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
        if task.due_date is None:
            lines.append(f"• {_esc(task.title)}")
            continue
        when = _when_label(task, today)
        lines.append(f"• <b>{when}</b> — {_esc(task.title)}")
    return "\n".join(lines)


def _when_label(task: Task, today: date) -> str:
    if task.due_date is None:
        return "📥"
    time_part = task.due_time.strftime("%H:%M") if task.due_time else ""
    if task.due_date < today:
        label = f"⚠️ {task.due_date:%d.%m}"
    elif task.due_date == today:
        return time_part or "—"
    else:
        label = f"{task.due_date:%d.%m}"
    if time_part:
        label += f" {time_part}"
    return label


def format_day_title(on_date: date) -> str:
    return f"Задачи на {on_date.day}.{on_date.month:02d}"


def format_reminder(task: Task) -> str:
    when = (
        format_due_ru(task.due_date, task.due_time)
        if task.due_date
        else "без даты"
    )
    lines = [
        "⏰ <b>Напоминание</b>",
        "",
        f"<b>{_esc(task.title)}</b>",
        f"📅 {_esc(when)}",
    ]
    if task.notes:
        lines.append(f"📝 {_esc(task.notes)}")
    return "\n".join(lines)


def task_button_label(task: Task, limit: int = 36) -> str:
    if task.due_date is None:
        label = f"📥 {task.title}"
    else:
        time_part = task.due_time.strftime("%H:%M") if task.due_time else ""
        label = f"{time_part} {task.title}".strip()
    if len(label) > limit:
        label = label[: limit - 1] + "…"
    return label
