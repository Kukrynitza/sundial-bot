from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .models import MovieCard, MovieHit, RatedItem


def _short(text: str, limit: int = 56) -> str:
    value = (text or "").strip()
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


def menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔍 Найти фильм", callback_data="movies:search"),
                InlineKeyboardButton(text="📝 Мои оценки", callback_data="movies:rated"),
            ],
            [
                InlineKeyboardButton(
                    text="🕒 Хочу посмотреть", callback_data="movies:watchlist"
                ),
                InlineKeyboardButton(
                    text="📤 В Letterboxd", callback_data="movies:export"
                ),
            ],
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
        ]
    )


def results_kb(hits: list[MovieHit]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for hit in hits:
        icon = "📺" if hit.is_tv else "🎬"
        year = f" ({hit.year})" if hit.year else ""
        label = f"{icon} {_short(hit.title)}{year} · {hit.kind_label}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=_short(label, 64),
                    callback_data=f"movies:pick:{hit.media_type}:{hit.tmdb_id}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def watchlist_kb(
    media_type: str,
    tmdb_id: int,
    in_watchlist: bool,
) -> InlineKeyboardMarkup:
    if in_watchlist:
        toggle = InlineKeyboardButton(
            text="Убрать из watchlist",
            callback_data=f"movies:unwatch:{media_type}:{tmdb_id}",
        )
    else:
        toggle = InlineKeyboardButton(
            text="🕒 Хочу посмотреть",
            callback_data=f"movies:watch:{media_type}:{tmdb_id}",
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [toggle],
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
        ]
    )


def card_kb(card: MovieCard) -> InlineKeyboardMarkup:
    return watchlist_kb(card.media_type, card.tmdb_id, card.in_watchlist)


def items_kb(
    items: list[RatedItem],
    *,
    show_rating: bool = True,
    limit: int = 15,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for item in items[:limit]:
        icon = "📺" if item.is_tv else "🎬"
        year = f" ({item.year})" if item.year else ""
        prefix = ""
        if show_rating and item.my_rating is not None:
            prefix = f"{item.my_rating:g} · "
        label = f"{prefix}{icon} {_short(item.title)}{year}"
        rows.append(
            [
                InlineKeyboardButton(
                    text=_short(label, 64),
                    callback_data=f"movies:pick:{item.media_type}:{item.tmdb_id}",
                )
            ]
        )
    if show_rating:
        file_row = InlineKeyboardButton(
            text="📄 Все оценки файлом",
            callback_data="movies:rated_file",
        )
    else:
        file_row = InlineKeyboardButton(
            text="📄 Весь список файлом",
            callback_data="movies:watchlist_file",
        )
    rows.append([file_row])
    rows.append([InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
