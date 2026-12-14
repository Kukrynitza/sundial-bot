from __future__ import annotations

import html
import logging
import re

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from app.core import topics
from app.core.config import settings
from app.core.owner import is_owner
from app.core.ui import REPLY_MENU_TEXTS, render

from . import api
from .formatting import (
    format_card,
    format_rated,
    format_search_results,
    format_watchlist,
    items_txt,
    letterboxd_csv,
)
from .keyboards import (
    card_kb,
    items_kb,
    menu_kb,
    results_kb,
    watchlist_kb,
)

log = logging.getLogger(__name__)
router = Router(name="movies")

MENU_TEXT = (
    "🎬 <b>Кино</b>\n\n"
    "Оценки и watchlist хранятся в TMDB.\n"
    "Напиши название фильма или сериала или выбери действие."
)


class MovieStates(StatesGroup):
    waiting_query = State()
    waiting_rating = State()


class MovieTopicFilter(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        if message.chat.type == "private":
            return False
        if not topics.enabled() or message.chat.id != settings.group_chat_id:
            return False
        return topics.classify(message.message_thread_id) == topics.MOVIES


def _error(exc: Exception) -> str:
    return html.escape(str(exc))


def _parse_rating(text: str) -> float | None:
    value = (text or "").strip().replace(",", ".")
    if not re.fullmatch(r"\d{1,2}(\.\d)?", value):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    if not 0.5 <= number <= 10.0:
        return None
    if abs(number * 2 - round(number * 2)) > 1e-9:
        return None
    return number


def _looks_numeric(text: str) -> bool:
    return bool(re.fullmatch(r"\d{1,2}([.,]\d+)?", (text or "").strip()))


async def _allowed(event: Message | CallbackQuery) -> bool:
    return await is_owner(event.from_user.id)


async def _search(message: Message, state: FSMContext, query: str) -> None:
    await state.clear()
    status = await message.answer("🔍 Ищу…")
    try:
        hits = await api.smart_search(query)
    except api.TmdbError as exc:
        await status.edit_text(_error(exc))
        return
    if not hits:
        await status.edit_text(
            "Ничего не нашёл. Проверь название или напиши его иначе."
        )
        return
    await api.attach_directors(hits)
    await status.edit_text(
        format_search_results(hits),
        reply_markup=results_kb(hits),
    )
    if message.chat.type == "private":
        await state.set_state(MovieStates.waiting_query)


async def _send_card(message: Message, card) -> None:
    caption = format_card(card)
    keyboard = card_kb(card)
    if card.poster:
        if len(caption) > 1000:
            caption = format_card(card, overview_limit=250)
        try:
            await message.answer_photo(
                card.poster,
                caption=caption,
                reply_markup=keyboard,
            )
            return
        except Exception:
            log.warning("Не удалось отправить постер", exc_info=True)
    await message.answer(caption, reply_markup=keyboard)


async def _apply_rating(
    message: Message,
    state: FSMContext,
    pending: dict,
    rating: float,
) -> None:
    media_type = str(pending.get("media_type") or "movie")
    try:
        tmdb_id = int(pending.get("tmdb_id") or 0)
    except (TypeError, ValueError):
        tmdb_id = 0
    if not tmdb_id:
        await state.clear()
        await message.answer("Фильм потерялся, начни поиск заново.")
        return
    try:
        await api.rate(media_type, tmdb_id, rating)
    except api.TmdbError as exc:
        await message.answer(_error(exc))
        return

    await state.clear()
    title = html.escape(str(pending.get("title") or ""))
    year = pending.get("year")
    suffix = f" ({year})" if year else ""
    await message.answer(
        f"✅ Оценка <b>{rating:g}</b> сохранена в TMDB: "
        f"<b>{title}</b>{suffix}",
        reply_markup=menu_kb(),
    )


async def _fetch_rated() -> list[api.RatedItem]:
    return await api.rated_items()


async def _export_csv(message: Message) -> None:
    try:
        items = await api.rated_items()
    except api.TmdbError as exc:
        await message.answer(_error(exc))
        return
    data = letterboxd_csv(items)
    if data.count(b"\n") <= 1:
        await message.answer("Нет оценённых фильмов для экспорта.")
        return
    await message.answer_document(
        BufferedInputFile(data, filename="letterboxd.csv"),
        caption=(
            "CSV для импорта в Letterboxd: letterboxd.com/import\n"
            "Сериалы в экспорт не входят."
        ),
    )


async def _send_items_file(message: Message, *, watchlist: bool) -> None:
    try:
        if watchlist:
            items = await api.watchlist_items()
        else:
            items = await api.rated_items()
    except api.TmdbError as exc:
        await message.answer(_error(exc))
        return
    if not items:
        await message.answer("Список пуст.")
        return
    data = items_txt(items, watchlist=watchlist)
    filename = "movies_watchlist.txt" if watchlist else "movies_rated.txt"
    title = "Хочу посмотреть" if watchlist else "Мои оценки"
    await message.answer_document(
        BufferedInputFile(data, filename=filename),
        caption=f"📄 {title}: {len(items)}",
    )


@router.message(Command("movies"))
async def cmd_movies(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        await _search(message, state, parts[1].strip())
        return
    await state.clear()
    await message.answer(MENU_TEXT, reply_markup=menu_kb())


@router.message(Command("movies_rated"))
async def cmd_movies_rated(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    try:
        items = await _fetch_rated()
    except api.TmdbError as exc:
        await message.answer(_error(exc))
        return
    await message.answer(
        format_rated(items),
        reply_markup=items_kb(items, show_rating=True),
    )


@router.message(Command("movies_watchlist"))
async def cmd_movies_watchlist(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    try:
        items = await api.watchlist_items()
    except api.TmdbError as exc:
        await message.answer(_error(exc))
        return
    await message.answer(
        format_watchlist(items),
        reply_markup=items_kb(items, show_rating=False),
    )


@router.message(Command("movies_export"))
async def cmd_movies_export(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _export_csv(message)


@router.message(F.text == "🎬 Кино")
async def reply_movies(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.set_state(MovieStates.waiting_query)
    await message.answer(
        "🎬 <b>Кино</b>\n\nНапиши название фильма или сериала."
    )


async def _show_items(
    callback: CallbackQuery,
    state: FSMContext,
    *,
    watchlist: bool,
) -> None:
    await callback.answer()
    await state.clear()
    try:
        if watchlist:
            items = await api.watchlist_items()
            text = format_watchlist(items)
            keyboard = items_kb(items, show_rating=False)
        else:
            items = await api.rated_items()
            text = format_rated(items)
            keyboard = items_kb(items, show_rating=True)
    except api.TmdbError as exc:
        await render(callback, _error(exc), menu_kb())
        return
    await render(callback, text, keyboard)


@router.callback_query(F.data.in_({"menu:movies", "movies:menu"}))
async def cb_movies_menu(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await render(callback, MENU_TEXT, menu_kb())


@router.callback_query(F.data == "movies:search")
async def cb_movies_search(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.set_state(MovieStates.waiting_query)
    await render(callback, "🔍 Напиши название фильма или сериала.", None)


@router.callback_query(F.data == "movies:rated")
async def cb_movies_rated(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await _show_items(callback, state, watchlist=False)


@router.callback_query(F.data == "movies:watchlist")
async def cb_movies_watchlist(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await _show_items(callback, state, watchlist=True)


@router.callback_query(F.data == "movies:export")
async def cb_movies_export(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    if callback.message is not None:
        await _export_csv(callback.message)


@router.callback_query(F.data == "movies:rated_file")
async def cb_movies_rated_file(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    if callback.message is not None:
        await _send_items_file(callback.message, watchlist=False)


@router.callback_query(F.data == "movies:watchlist_file")
async def cb_movies_watchlist_file(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    if callback.message is not None:
        await _send_items_file(callback.message, watchlist=True)


@router.callback_query(F.data.startswith("movies:pick:"))
async def cb_movies_pick(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    media_type = parts[2] if parts[2] in {"movie", "tv"} else "movie"
    try:
        tmdb_id = int(parts[3])
    except ValueError:
        return

    try:
        card = await api.get_card(media_type, tmdb_id)
    except api.TmdbError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await callback.answer()
    if callback.message is None:
        return
    await _send_card(callback.message, card)
    await state.set_state(MovieStates.waiting_rating)
    await state.update_data(
        pending={
            "media_type": media_type,
            "tmdb_id": tmdb_id,
            "title": card.title,
            "year": card.year,
        }
    )


@router.callback_query(F.data.startswith("movies:watch:"))
async def cb_movies_watch(callback: CallbackQuery) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    media_type = parts[2] if parts[2] in {"movie", "tv"} else "movie"
    try:
        tmdb_id = int(parts[3])
    except ValueError:
        return
    try:
        await api.set_watchlist(media_type, tmdb_id, True)
    except api.TmdbError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Добавлено в «Хочу посмотреть»")
    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=watchlist_kb(media_type, tmdb_id, True)
            )
        except Exception:
            pass


@router.callback_query(F.data.startswith("movies:unwatch:"))
async def cb_movies_unwatch(callback: CallbackQuery) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    media_type = parts[2] if parts[2] in {"movie", "tv"} else "movie"
    try:
        tmdb_id = int(parts[3])
    except ValueError:
        return
    try:
        await api.set_watchlist(media_type, tmdb_id, False)
    except api.TmdbError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Убрано из watchlist")
    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=watchlist_kb(media_type, tmdb_id, False)
            )
        except Exception:
            pass


@router.message(
    StateFilter(MovieStates.waiting_query, MovieStates.waiting_rating),
    F.text,
    ~F.text.startswith("/"),
    ~F.text.in_(REPLY_MENU_TEXTS),
)
async def handle_movie_state_text(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    text = (message.text or "").strip()
    if not text:
        return
    state_name = await state.get_state()
    data = await state.get_data()
    pending = data.get("pending")
    if state_name == MovieStates.waiting_rating.state and isinstance(pending, dict):
        rating = _parse_rating(text)
        if rating is not None:
            await _apply_rating(message, state, pending, rating)
            return
        if _looks_numeric(text):
            await message.answer(
                "Оценка должна быть от 0.5 до 10 с шагом 0.5. "
                "Например 8 или 8,5."
            )
            return
    await _search(message, state, text)


@router.message(
    F.text,
    ~F.text.startswith("/"),
    ~F.text.in_(REPLY_MENU_TEXTS),
    MovieTopicFilter(),
)
async def handle_movie_topic_text(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    text = (message.text or "").strip()
    if not text:
        return
    await _search(message, state, text)
