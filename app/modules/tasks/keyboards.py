from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core.ui import nav_rows

from .formatting import task_button_label
from .models import KIND_EVENT, Task

TASK_REMINDERS = (5, 10, 30, 60, 180, 1440, 0)
EVENT_REMINDERS = (10, 30, 60, 180, 720, 1440, 2880, 0)


def _reminder_label(minutes: int) -> str:
    if minutes == 0:
        return "Без напоминания"
    if minutes % 1440 == 0:
        days = minutes // 1440
        if days == 1:
            return "1 день"
        if 2 <= days <= 4:
            return f"{days} дня"
        return f"{days} дней"
    if minutes % 60 == 0:
        return f"{minutes // 60} ч"
    return f"{minutes} мин"


def tasks_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Добавить", callback_data="tasks:add"),
                InlineKeyboardButton(text="📥 Входящие", callback_data="tasks:inbox"),
            ],
            [
                InlineKeyboardButton(text="☀️ Сегодня", callback_data="tasks:today"),
                InlineKeyboardButton(text="📆 Ближайшие", callback_data="tasks:week"),
            ],
            [
                InlineKeyboardButton(text="🗂️ Выполненные", callback_data="tasks:done"),
                InlineKeyboardButton(text="🕓 Прошедшие", callback_data="tasks:past"),
            ],
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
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
        if task.is_event:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"🎪 {label}",
                        callback_data=f"task:card:{task.id}:{view}",
                    )
                ]
            )
        elif task.is_done:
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
    open_tasks = any(not task.is_done and not task.is_event for task in tasks)
    if with_batch and open_tasks:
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
        [InlineKeyboardButton(text="➕ Добавить", callback_data="tasks:add")]
    )
    rows.extend(nav_rows())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def task_card_kb(
    task_id: int,
    view: str,
    is_done: bool,
    is_event: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if is_event:
        rows.append(
            [
                InlineKeyboardButton(
                    text="📅 Сдвинуть",
                    callback_data=f"task:resched:{task_id}:{view}",
                ),
                InlineKeyboardButton(
                    text="✏️ Изменить",
                    callback_data=f"task:edit:{task_id}:{view}",
                ),
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text="🗑️ Удалить",
                    callback_data=f"task:del:{task_id}:{view}",
                )
            ]
        )
    elif is_done:
        rows.append(
            [
                InlineKeyboardButton(
                    text="↩️ Вернуть",
                    callback_data=f"task:reopen:{task_id}:{view}",
                ),
                InlineKeyboardButton(
                    text="🗑️ Удалить",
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
                    text="🗑️ Удалить",
                    callback_data=f"task:del:{task_id}:{view}",
                ),
            ]
        )
    rows.extend(nav_rows(back=f"tasks:{view}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def reschedule_kb(task_id: int, view: str, is_event: bool = False) -> InlineKeyboardMarkup:
    def button(label: str, option: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            text=label,
            callback_data=f"task:resched:{task_id}:{view}:{option}",
        )

    rows = [
        [button("Сегодня", "today"), button("Завтра", "tomorrow"), button("Послезавтра", "day2")],
        [button("Выходные", "weekend"), button("Через неделю", "week")],
        [button("+1 день", "plus1"), button("+1 неделя", "plus7")],
    ]
    if is_event:
        rows.append([button("📅 Выбрать дату", "pick")])
    else:
        rows.append([button("📅 Выбрать дату", "pick"), button("Убрать дату", "clear")])
    rows.extend(nav_rows(back=f"task:card:{task_id}:{view}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def edit_kb(
    task_id: int,
    view: str,
    is_event: bool = False,
    has_time: bool = True,
) -> InlineKeyboardMarkup:
    def button(label: str, field: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(
            text=label,
            callback_data=f"task:field:{field}:{task_id}:{view}",
        )

    rows = [
        [button("Название", "title"), button("Категория", "category")],
        [button("Дата", "date"), button("Начало" if is_event else "Время", "time")],
    ]
    if is_event:
        rows.append([button("Конец", "end")])
        rows.append([button("Повтор", "repeat")])
    bottom: list[InlineKeyboardButton] = []
    if is_event or has_time:
        bottom.append(button("Напоминание", "reminder"))
    bottom.append(button("Заметки", "notes"))
    rows.append(bottom)
    rows.append([button("Тип: мероприятие/задача", "kind")])
    rows.extend(nav_rows(back=f"task:card:{task_id}:{view}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kind_kb(task_id: int, view: str, is_event: bool) -> InlineKeyboardMarkup:
    target = "task" if is_event else "event"
    label = "Сделать задачей" if is_event else "Сделать мероприятием"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"task:setkind:{target}:{task_id}:{view}",
                )
            ],
            *nav_rows(back=f"task:edit:{task_id}:{view}"),
        ]
    )


def recurrence_kb(
    *,
    task_id: int | None = None,
    view: str = "today",
) -> InlineKeyboardMarkup:
    if task_id is None:
        prefix = "draft:repeat:"
        back = "draft:edit"
    else:
        prefix = f"task:repeat:"
        back = f"task:edit:{task_id}:{view}"

    def button(label: str, code: str) -> InlineKeyboardButton:
        data = prefix + code
        if task_id is not None:
            data += f":{task_id}:{view}"
        return InlineKeyboardButton(text=label, callback_data=data)

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [button("Нет", "none"), button("Ежедневно", "daily")],
            [button("Еженедельно", "weekly"), button("Ежемесячно", "monthly")],
            [button("Ежегодно", "yearly")],
            [button("Каждые N дней", "custom")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data=back)],
        ]
    )


def hosting_kb(url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Открыть панель", url=url)],
            [
                InlineKeyboardButton(text="✅ Продлил", callback_data="hosting:done"),
                InlineKeyboardButton(text="⏰ +1 день", callback_data="hosting:plus1"),
            ],
        ]
    )


def reminder_kb(task_id: int, view: str, is_event: bool = False) -> InlineKeyboardMarkup:
    options = EVENT_REMINDERS if is_event else TASK_REMINDERS
    active = [
        InlineKeyboardButton(
            text=_reminder_label(minutes),
            callback_data=f"task:remind:{task_id}:{view}:{minutes}",
        )
        for minutes in options[:-1]
    ]
    rows = [active[index : index + 3] for index in range(0, len(active), 3)]
    rows.append(
        [
            InlineKeyboardButton(
                text=_reminder_label(0),
                callback_data=f"task:remind:{task_id}:{view}:0",
            )
        ]
    )
    rows.extend(nav_rows(back=f"task:edit:{task_id}:{view}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def draft_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Сохранить", callback_data="draft:save"),
                InlineKeyboardButton(text="✏️ Изменить", callback_data="draft:edit"),
            ],
            [
                InlineKeyboardButton(
                    text="🎤 Перезаписать",
                    callback_data="draft:rewrite",
                )
            ],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="draft:cancel")],
        ]
    )


def draft_edit_kb(is_event: bool = False, has_time: bool = True) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="Название", callback_data="draft:field:title"),
            InlineKeyboardButton(text="Категория", callback_data="draft:field:category"),
        ],
        [
            InlineKeyboardButton(text="Дата", callback_data="draft:field:date"),
            InlineKeyboardButton(
                text="Начало" if is_event else "Время",
                callback_data="draft:field:time",
            ),
        ],
    ]
    if is_event:
        rows.append(
            [InlineKeyboardButton(text="Конец", callback_data="draft:field:end")]
        )
        rows.append(
            [InlineKeyboardButton(text="Повтор", callback_data="draft:field:repeat")]
        )
    bottom: list[InlineKeyboardButton] = []
    if is_event or has_time:
        bottom.append(
            InlineKeyboardButton(text="Напоминание", callback_data="draft:field:reminder")
        )
    bottom.append(InlineKeyboardButton(text="Заметки", callback_data="draft:field:notes"))
    rows.append(bottom)
    rows.append(
        [
            InlineKeyboardButton(
                text="Тип: мероприятие/задача",
                callback_data="draft:kind",
            )
        ]
    )
    rows.append(
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="draft:back")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def draft_reminder_kb(is_event: bool = False) -> InlineKeyboardMarkup:
    options = EVENT_REMINDERS if is_event else TASK_REMINDERS
    active = [
        InlineKeyboardButton(
            text=_reminder_label(minutes),
            callback_data=f"draft:remind:{minutes}",
        )
        for minutes in options[:-1]
    ]
    rows = [active[index : index + 3] for index in range(0, len(active), 3)]
    rows.append(
        [
            InlineKeyboardButton(
                text=_reminder_label(0),
                callback_data="draft:remind:0",
            )
        ]
    )
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="draft:edit")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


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
        ],
        *nav_rows(),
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
