"""Шаблон модуля: скопируй папку, переименуй и добавь в MODULES в app/bot.py."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.core.commands import CommandInfo
from app.core.module import MenuItem, Module
from app.core.owner import is_owner
from app.core.ui import back_to_menu_kb, render

router = Router(name="template")


@router.message(Command("template_demo"))
async def cmd_template(message: Message) -> None:
    if not await is_owner(message.from_user.id):
        return
    await message.answer(
        "🧩 Это шаблон модуля. Замени текст на свою функцию.",
        reply_markup=back_to_menu_kb(),
    )


@router.callback_query(F.data == "menu:template")
async def cb_template(callback: CallbackQuery) -> None:
    if not await is_owner(callback.from_user.id):
        return
    await callback.answer()
    await render(
        callback,
        "🧩 <b>Шаблон</b>\n\nЗдесь будет твоя функция.",
        back_to_menu_kb(),
    )


module = Module(
    name="template",
    router=router,
    menus=(MenuItem("🧩 Шаблон", "menu:template", row=2),),
    commands=(CommandInfo("template_demo", "Пример команды модуля", order=200),),
    help_text="🧩 /template_demo — пример модуля.",
)
