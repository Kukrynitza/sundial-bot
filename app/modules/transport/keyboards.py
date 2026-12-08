from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
)

from app.core import clock
from app.core.ui import main_menu_reply_kb

from .models import Trip

QUICK_CITIES = ["Минск", "Гомель", "Витебск", "Могилёв", "Брест", "Гродно"]

MONTHS_RU = [
    "",
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
]
WEEKDAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def main_menu_kb() -> ReplyKeyboardMarkup:
    return main_menu_reply_kb()


def watches_kb(watches: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for watch in watches:
        label = str(watch.get("label", ""))[:32]
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"❌ {label}",
                    callback_data=f"unwatch:{watch['id']}",
                )
            ]
        )
    if len(watches) > 1:
        rows.append(
            [
                InlineKeyboardButton(
                    text="❌ Остановить все",
                    callback_data="unwatch_all",
                )
            ]
        )
    rows.append(
        [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def transport_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚆 Поезда",
                    callback_data="menu:search_train",
                ),
                InlineKeyboardButton(
                    text="🚌 Автобусы",
                    callback_data="menu:search_bus",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🚆+🚌 Всё",
                    callback_data="menu:search_all",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔔 Наблюдения",
                    callback_data="menu:watches",
                )
            ],
            [
                InlineKeyboardButton(
                    text="💡 Подсказка",
                    callback_data="menu:hint",
                )
            ],
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
        ]
    )


def watch_keyboard(trips: list[Trip], token: str) -> InlineKeyboardMarkup | None:
    sold_out = [(index, trip) for index, trip in enumerate(trips) if trip.is_sold_out]
    if not sold_out:
        return None

    rows: list[list[InlineKeyboardButton]] = []
    for index, trip in sold_out[:8]:
        label = f"🔔 {trip.departure:%H:%M}"
        if trip.trip_number:
            label += f" {trip.trip_number.strip()[:12]}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"watch:{token}:{index}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _footer(back_callback: str | None = "flow_back") -> list[InlineKeyboardButton]:
    row: list[InlineKeyboardButton] = []
    if back_callback:
        row.append(InlineKeyboardButton(text="🔙 Назад", callback_data=back_callback))
    row.append(InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"))
    row.append(InlineKeyboardButton(text="❌ Отмена", callback_data="flow_cancel"))
    return row


def cities_kb(direction: str, *, back: bool = True) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for city in QUICK_CITIES:
        row.append(
            InlineKeyboardButton(
                text=city,
                callback_data=f"city_{direction}:{city}",
            )
        )
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    rows.append(
        [
            InlineKeyboardButton(
                text="✏️ Ввести город",
                callback_data=f"city_{direction}_text",
            )
        ]
    )
    rows.append(_footer("flow_back" if back else None))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def calendar_kb(
    year: int,
    month: int,
    *,
    today: date | None = None,
    max_date: date | None = None,
    back_callback: str = "flow_back",
) -> InlineKeyboardMarkup:
    today = today or clock.today()
    max_date = max_date or (today + timedelta(days=90))

    prev_year, prev_month = (year, month - 1) if month > 1 else (year - 1, 12)
    next_year, next_month = (year, month + 1) if month < 12 else (year + 1, 1)

    prev_allowed = (prev_year, prev_month) >= (today.year, today.month)
    next_allowed = date(next_year, next_month, 1) <= max_date

    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="◀",
                callback_data=f"cal:prev:{year}:{month}" if prev_allowed else "cal:noop",
            ),
            InlineKeyboardButton(
                text=f"{MONTHS_RU[month]} {year}",
                callback_data="cal:noop",
            ),
            InlineKeyboardButton(
                text="▶",
                callback_data=f"cal:next:{year}:{month}" if next_allowed else "cal:noop",
            ),
        ],
        [
            InlineKeyboardButton(text=day, callback_data="cal:noop")
            for day in WEEKDAYS_RU
        ],
    ]

    for week in calendar.monthcalendar(year, month):
        week_row: list[InlineKeyboardButton] = []
        for day in week:
            if day == 0:
                week_row.append(InlineKeyboardButton(text=" ", callback_data="cal:noop"))
                continue
            current = date(year, month, day)
            if current < today or current > max_date:
                week_row.append(InlineKeyboardButton(text="·", callback_data="cal:noop"))
            elif current == today:
                week_row.append(
                    InlineKeyboardButton(
                        text=f"[{day}]",
                        callback_data=f"cal:day:{current.isoformat()}",
                    )
                )
            else:
                week_row.append(
                    InlineKeyboardButton(
                        text=str(day),
                        callback_data=f"cal:day:{current.isoformat()}",
                    )
                )
        rows.append(week_row)

    quick_row = [
        InlineKeyboardButton(
            text="Сегодня",
            callback_data=f"cal:day:{today.isoformat()}",
        )
    ]
    tomorrow = today + timedelta(days=1)
    if tomorrow <= max_date:
        quick_row.append(
            InlineKeyboardButton(
                text="Завтра",
                callback_data=f"cal:day:{tomorrow.isoformat()}",
            )
        )
    rows.append(quick_row)
    rows.append(_footer(back_callback))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def transport_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🚆 Поезда", callback_data="transport:train"),
                InlineKeyboardButton(text="🚌 Автобусы", callback_data="transport:bus"),
            ],
            [
                InlineKeyboardButton(
                    text="🚆+🚌 Всё",
                    callback_data="transport:all",
                )
            ],
            _footer("flow_back"),
        ]
    )


def results_kb(
    token: str,
    page: int,
    total_pages: int,
    page_items: list[tuple[int, Trip]],
    *,
    atlas_url: str | None = None,
    bzd_url: str | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    for global_index, trip in page_items:
        if not trip.is_sold_out:
            continue
        label = f"🔔 {trip.departure:%H:%M}"
        if trip.trip_number:
            label += f" {trip.trip_number.strip()[:12]}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"watch:{token}:{global_index}",
                )
            ]
        )

    if total_pages > 1:
        left = f"page:{token}:{page - 1}" if page > 1 else "cal:noop"
        right = f"page:{token}:{page + 1}" if page < total_pages else "cal:noop"
        rows.append(
            [
                InlineKeyboardButton(text="◀", callback_data=left),
                InlineKeyboardButton(
                    text=f"{page}/{total_pages}",
                    callback_data="cal:noop",
                ),
                InlineKeyboardButton(text="▶", callback_data=right),
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="🧭 С пересадками",
                callback_data=f"transfer:{token}",
            )
        ]
    )

    links: list[InlineKeyboardButton] = []
    if atlas_url:
        links.append(InlineKeyboardButton(text="🔎 AtlasBus", url=atlas_url))
    if bzd_url:
        links.append(InlineKeyboardButton(text="🔎 БЧ", url=bzd_url))
    if links:
        rows.append(links)

    rows.append(
        [
            InlineKeyboardButton(text="🔁 Другая дата", callback_data="flow_date"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            InlineKeyboardButton(text="❌ Закрыть", callback_data="flow_cancel"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def transfer_confirm_kb(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔎 Искать",
                    callback_data=f"transfer_go:{token}",
                ),
                InlineKeyboardButton(text="❌ Отмена", callback_data="flow_cancel"),
            ]
        ]
    )


def transfer_results_kb(
    leg_token: str,
    origin_token: str,
    legs: list[Trip],
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    sold_out = [(index, leg) for index, leg in enumerate(legs) if leg.is_sold_out]

    for index, leg in sold_out:
        label = f"🔔 {leg.departure:%H:%M} {leg.from_city} → {leg.to_city}"
        if len(label) > 60:
            label = label[:59] + "…"
        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"watch:{leg_token}:{index}",
                )
            ]
        )

    if sold_out:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🔔 Следить за всеми",
                    callback_data=f"watch_all:{leg_token}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="🔁 Обновить",
                callback_data=f"transfer_go:{origin_token}",
            ),
            InlineKeyboardButton(text="🗓 Другая дата", callback_data="flow_date"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            InlineKeyboardButton(text="❌ Закрыть", callback_data="flow_cancel"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def recent_kb(routes: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for route in routes:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🕘 {route['from_city']} → {route['to_city']}",
                    callback_data=f"recent:{route['id']}",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(text="🔎 Новый поиск", callback_data="search_new"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            InlineKeyboardButton(text="❌ Закрыть", callback_data="flow_cancel"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
