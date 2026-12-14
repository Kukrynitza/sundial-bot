"""Модуль кино: поиск, оценки и watchlist в TMDB."""

from __future__ import annotations

from aiogram import Router

from app.core.commands import CommandInfo
from app.core.module import MenuItem, Module

from . import router as handlers_router

router = Router(name="movies")
router.include_router(handlers_router.router)


module = Module(
    name="movies",
    router=router,
    menus=(MenuItem("🎬 Кино", "menu:movies", row=3),),
    commands=(
        CommandInfo("movies", "Кино: меню и поиск по названию", order=100),
        CommandInfo("movies_rated", "Мои оценки фильмов", order=101),
        CommandInfo("movies_watchlist", "Хочу посмотреть", order=102),
        CommandInfo("movies_export", "Экспорт оценок в Letterboxd", order=103),
    ),
    help_text=(
        "🎬 <b>Кино</b>\n"
        "• /movies — меню и поиск\n"
        "• /movies &lt;название&gt; — найти фильм или сериал\n"
        "• /movies_rated — мои оценки\n"
        "• /movies_watchlist — хочу посмотреть\n"
        "• /movies_export — CSV для Letterboxd\n"
        "Оценки и watchlist хранятся в TMDB."
    ),
)
