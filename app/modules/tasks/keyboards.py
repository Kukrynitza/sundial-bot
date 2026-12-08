from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .formatting import task_button_label
from .models import Task


def tasks_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Добавить", callback_data="tasks:add"),
                InlineKeyboardButton(text="📋 Сегодня", callback_data="tasks:today"),
            ],
            [
                InlineKeyboardButton(text="📅 Неделя", callback_data="tasks:week"),
                InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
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
                InlineKeyboardButton(text="Дополнения", callback_data="draft:field:notes"),
            ],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="draft:back")],
        ]
    )


def task_card_kb(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Выполнено",
                    callback_data=f"task:done:{task_id}",
                ),
                InlineKeyboardButton(
                    text="✏️ Изменить",
                    callback_data=f"task:edit:{task_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="➡️ На завтра",
                    callback_data=f"task:move:{task_id}",
                ),
                InlineKeyboardButton(
                    text="🗑 Удалить",
                    callback_data=f"task:del:{task_id}",
                ),
            ],
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
        ]
    )


def task_list_kb(tasks: list[Task]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for task in tasks:
        rows.append(
            [
                InlineKeyboardButton(
                    text=task_button_label(task),
                    callback_data=f"task:done:{task.id}",
                ),
                InlineKeyboardButton(
                    text="✏️",
                    callback_data=f"task:edit:{task.id}",
                ),
                InlineKeyboardButton(
                    text="➡️",
                    callback_data=f"task:move:{task.id}",
                ),
                InlineKeyboardButton(
                    text="🗑",
                    callback_data=f"task:del:{task.id}",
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


def task_edit_kb(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Название",
                    callback_data=f"task:field:title:{task_id}",
                ),
                InlineKeyboardButton(
                    text="Дата",
                    callback_data=f"task:field:date:{task_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Время",
                    callback_data=f"task:field:time:{task_id}",
                ),
                InlineKeyboardButton(
                    text="Дополнения",
                    callback_data=f"task:field:notes:{task_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"task:card:{task_id}",
                )
            ],
        ]
    )


def confirm_delete_kb(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Да, удалить",
                    callback_data=f"task:del_yes:{task_id}",
                ),
                InlineKeyboardButton(
                    text="Нет",
                    callback_data=f"task:card:{task_id}",
                ),
            ]
        ]
    )


def back_to_tasks_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ К задачам", callback_data="tasks:main"),
                InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            ]
        ]
    )
