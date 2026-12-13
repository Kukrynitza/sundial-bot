from __future__ import annotations

import html
from datetime import date, time

from app.core import clock
from app.core.dates import format_due_ru

from .models import Task, TaskDraft


def _esc(value: object) -> str:
    return html.escape(str(value or ""))


def recurrence_label(code: str) -> str:
    if not code:
        return "нет"
    mapping = {
        "daily": "ежедневно",
        "weekly": "еженедельно",
        "monthly": "ежемесячно",
        "yearly": "ежегодно",
    }
    if code in mapping:
        return mapping[code]
    if code.startswith("every:"):
        try:
            days = int(code.split(":", 1)[1])
        except ValueError:
            return code
        return f"каждые {days} дн"
    return code


def format_lead(minutes: int) -> str:
    if minutes <= 0:
        return "без напоминания"
    if minutes % 1440 == 0:
        days = minutes // 1440
        if days == 1:
            return "1 день"
        if 2 <= days <= 4:
            return f"{days} дня"
        return f"{days} дней"
    if minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} ч"
    return f"{minutes} мин"


def _category_line(category: str) -> str | None:
    if not category:
        return None
    return f"🏷 #{_esc(category)}"


def _event_when(
    due_date: date | None,
    due_time: time | None,
    end_date: date | None,
    end_time: time | None,
) -> str:
    if due_date is None:
        return "📥 Без даты"
    start = due_time.strftime("%H:%M") if due_time else ""
    finish = end_time.strftime("%H:%M") if end_time else ""
    if end_date is None or end_date == due_date:
        when = format_due_ru(due_date, due_time)
        if start and finish and finish != start:
            when += f"–{finish}"
        return "📆 " + when
    left = f"{due_date:%d.%m}"
    if start:
        left += f" {start}"
    right = f"{end_date:%d.%m}"
    if finish:
        right += f" {finish}"
    return f"📆 {left} – {right}"


def _task_when(due_date: date | None, due_time: time | None) -> str:
    if due_date is None:
        return "📥 Без даты (Входящие)"
    return "📅 " + format_due_ru(due_date, due_time)


def format_draft(draft: TaskDraft) -> str:
    if draft.is_event:
        header = "🎪 <b>Новое мероприятие</b>"
        when = _event_when(draft.due_date, draft.due_time, draft.end_date, draft.end_time)
    else:
        header = "🎤 <b>Новая задача</b>"
        when = _task_when(draft.due_date, draft.due_time)

    lines = [header, "", f"<b>{_esc(draft.title)}</b>", when]
    category = _category_line(draft.category)
    if category:
        lines.append(category)
    if draft.is_event and draft.recurrence:
        lines.append(f"🔁 Повтор: {recurrence_label(draft.recurrence)}")
    if draft.notes:
        lines.append(f"📝 {_esc(draft.notes)}")
    if draft.remind_before > 0 and draft.due_date is not None and draft.due_time is not None:
        lines.append(f"⏰ Напомнить за {format_lead(draft.remind_before)}")
    return "\n".join(lines)


def format_task_card(task: Task) -> str:
    if task.is_done:
        icon = "✅"
    elif task.is_event:
        icon = "🎪"
    else:
        icon = "📌"

    if task.is_event:
        when = _event_when(task.due_date, task.due_time, task.end_date, task.end_time)
    else:
        when = _task_when(task.due_date, task.due_time)

    lines = [f"{icon} <b>{_esc(task.title)}</b>", when]
    category = _category_line(task.category)
    if category:
        lines.append(category)
    if task.is_event and task.recurrence:
        lines.append(f"🔁 Повтор: {recurrence_label(task.recurrence)}")
    if task.repeat_days > 0:
        lines.append(f"🔁 Каждые {task.repeat_days} дн")
    if task.notes:
        lines.append(f"📝 {_esc(task.notes)}")
    if (
        task.due_date is not None
        and task.due_time is not None
        and task.remind_before > 0
        and not task.is_done
    ):
        lines.append(f"⏰ Напомнить за {format_lead(task.remind_before)}")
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
        mark = "🎪 " if task.is_event else ""
        tail = f" · <i>#{_esc(task.category)}</i>" if task.category else ""
        lines.append(f"• <b>{when}</b> {mark}{_esc(task.title)}{tail}")
    return "\n".join(lines)


def _when_label(task: Task, today: date) -> str:
    if task.due_date is None:
        return "📥"
    if task.is_event:
        end_date = task.end_date or task.due_date
        start = task.due_time.strftime("%H:%M") if task.due_time else ""
        finish = task.end_time.strftime("%H:%M") if task.end_time else ""
        if end_date == task.due_date:
            times = start
            if finish and finish != start:
                times = f"{start}–{finish}"
            if task.due_date == today:
                return times or "—"
            return f"{task.due_date:%d.%m} {times}".strip()
        return f"{task.due_date:%d.%m}–{end_date:%d.%m}"
    time_part = task.due_time.strftime("%H:%M") if task.due_time else ""
    if task.due_date < today and not task.is_done:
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
    if task.category:
        lines.append(_category_line(task.category) or "")
    if task.notes:
        lines.append(f"📝 {_esc(task.notes)}")
    return "\n".join(lines)


def split_text(text: str, limit: int = 4000) -> list[str]:
    rest = (text or "").strip()
    if not rest:
        return []
    chunks: list[str] = []
    while len(rest) > limit:
        cut = rest.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = rest.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        chunks.append(rest)
    return chunks


def task_button_label(task: Task, limit: int = 36) -> str:
    if task.due_date is None:
        label = task.title
    elif task.is_event:
        end_date = task.end_date or task.due_date
        start = task.due_time.strftime("%H:%M") if task.due_time else ""
        if end_date == task.due_date and start:
            finish = task.end_time.strftime("%H:%M") if task.end_time else ""
            label = f"{start}–{finish} {task.title}".strip() if finish else f"{start} {task.title}"
        else:
            label = f"{task.due_date:%d.%m} {task.title}"
    else:
        time_part = task.due_time.strftime("%H:%M") if task.due_time else ""
        label = f"{time_part} {task.title}".strip()
    if len(label) > limit:
        label = label[: limit - 1] + "…"
    return label
