from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .formatting import task_button_label
from .models import Task


def tasks_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Добавить", callback_data="tasks:add"),
                InlineKeyboardButton(text="📥 Входящие", callback_data="tasks:inbox"),
            ],
            [
                InlineKeyboardButton(text="📅 Сегодня", callback_data="tasks:today"),
                InlineKeyboardButton(text="🗓 Ближайшие", callback_data="tasks:week"),
            ],
            [
                InlineKeyboardButton(text="✅ Выполненные", callback_data="tasks:done"),
                InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            ],
        ]
    )


def task_list_kb(
    tasks: list[Task],
    view: str,
    *,
    with_batch: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for task in tasks:
        label = task_button_label(task)
        if task.is_done:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"✅ {label}",
                        callback_data=f"task:card:{task.id}:{view}",
                    )
                ]
            )
        else:
            rows.append(
                [
                    InlineKeyboardButton(
                        text="✅",
                        callback_data=f"task:done:{task.id}:{view}",
                    ),
                    InlineKeyboardButton(
                        text=label,
                        callback_data=f"task:card:{task.id}:{view}",
                    ),
                ]
            )
    if with_batch and any(not task.is_done for task in tasks):
        rows.append(
            [
                InlineKeyboardButton(
                    text="✅ Закрыть все",
                    callback_data=f"tasks:close_all:{view}",
                ),
                InlineKeyboardButton(
                    text="➡️ Все на завтра",
                    callback_data=f"tasks:move_all:{view}",
                ),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(text="➕ Добавить", callback_data="tasks:add"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def task_card_kb(task_id: int, view: str, is_done: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if is_done:
        rows.append(
            [
                InlineKeyboardButton(
                    text="↩️ Вернуть",
                    callback_data=f"task:reopen:{task_id}:{view}",
                ),
                InlineKeyboardButton(
                    text="🗑 Удалить",
                    callback_data=f"task:del:{task_id}:{view}",
                ),
            ]
        )
    else:
        rows.append(
            [
                InlineKeyboardButton(
                    text="✅ Выполнено",
                    callback_data=f"task:done:{task_id}:{view}",
                ),
                InlineKeyboardButton(
                    text="📅 Перенести",
                    callback_data=f"task:resched:{task_id}:{view}",
                ),
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text="✏️ Изменить",
                    callback_data=f"task:edit:{task_id}:{view}",
                ),
                InlineKeyboardButton(
                    text="🗑 Удалить",
                    callback_data=f"task:del:{task_id}:{view}",
                ),
            ]
        )
    rows.append(
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"tasks:{view}")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def reschedule_kb(task_id: int, view: str) -> InlineKeyboardMarkup:
    def button(label: str, option: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            text=label,
            callback_data=f"task:resched:{task_id}:{view}:{option}",
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [button("Сегодня", "today"), button("Завтра", "tomorrow"), button("Послезавтра", "day2")],
            [button("Выходные", "weekend"), button("Через неделю", "week")],
            [button("+1 день", "plus1"), button("+1 неделя", "plus7")],
            [button("📅 Выбрать дату", "pick"), button("Убрать дату", "clear")],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"task:card:{task_id}:{view}",
                )
            ],
        ]
    )


def edit_kb(task_id: int, view: str) -> InlineKeyboardMarkup:
    def button(label: str, field: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            text=label,
            callback_data=f"task:field:{field}:{task_id}:{view}",
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [button("Название", "title"), button("Дата", "date")],
            [button("Время", "time"), button("Заметки", "notes")],
            [button("Напоминание", "reminder")],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"task:card:{task_id}:{view}",
                )
            ],
        ]
    )


def reminder_kb(task_id: int, view: str) -> InlineKeyboardMarkup:
    def button(label: str, minutes: int) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            text=label,
            callback_data=f"task:remind:{task_id}:{view}:{minutes}",
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [button("5 мин", 5), button("10 мин", 10), button("30 мин", 30)],
            [button("60 мин", 60), button("Без напоминания", 0)],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"task:edit:{task_id}:{view}",
                )
            ],
        ]
    )


def draft_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Сохранить", callback_data="draft:save"),
                InlineKeyboardButton(text="✏️ Изменить", callback_data="draft:edit"),
            ],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="draft:cancel")],
        ]
    )


def draft_edit_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Название", callback_data="draft:field:title"),
                InlineKeyboardButton(text="Дата", callback_data="draft:field:date"),
            ],
            [
                InlineKeyboardButton(text="Время", callback_data="draft:field:time"),
                InlineKeyboardButton(text="Заметки", callback_data="draft:field:notes"),
            ],
            [InlineKeyboardButton(text="Напоминание", callback_data="draft:field:reminder")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="draft:back")],
        ]
    )


def draft_reminder_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="5 мин", callback_data="draft:remind:5"),
                InlineKeyboardButton(text="10 мин", callback_data="draft:remind:10"),
                InlineKeyboardButton(text="30 мин", callback_data="draft:remind:30"),
            ],
            [
                InlineKeyboardButton(text="60 мин", callback_data="draft:remind:60"),
                InlineKeyboardButton(text="Без напоминания", callback_data="draft:remind:0"),
            ],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="draft:edit")],
        ]
    )


def confirm_delete_kb(task_id: int, view: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Да, удалить",
                    callback_data=f"task:del_yes:{task_id}:{view}",
                ),
                InlineKeyboardButton(
                    text="Нет",
                    callback_data=f"task:card:{task_id}:{view}",
                ),
            ]
        ]
    )


def batch_kb(view: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text="✅ Закрыть все",
                callback_data=f"tasks:close_all:{view}",
            ),
            InlineKeyboardButton(
                text="➡️ Все на завтра",
                callback_data=f"tasks:move_all:{view}",
            ),
        ],
        [
            InlineKeyboardButton(text="➕ Добавить", callback_data="tasks:add"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_tasks_kb(view: str = "today") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ К задачам", callback_data=f"tasks:{view}"),
                InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            ]
        ]
    )
