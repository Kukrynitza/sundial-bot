from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from app.core.module import Module
from app.core.owner import claim_owner, is_owner

log = logging.getLogger(__name__)

REPLY_MENU_TEXTS = frozenset(
    {
        "🏠 Меню",
        "🔎 Поиск",
        "📋 Задачи",
        "✅ Задачи",
        "🎬 Кино",
        "🔔 Наблюдения",
        "❓ Помощь",
    }
)


def main_menu_reply_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🏠 Меню"), KeyboardButton(text="🔎 Поиск")],
            [KeyboardButton(text="📋 Задачи"), KeyboardButton(text="🎬 Кино")],
            [KeyboardButton(text="🔔 Наблюдения"), KeyboardButton(text="❓ Помощь")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Минск → Витебск 20.12",
    )


def nav_rows(
    *,
    back: str | None = None,
    cancel: str | None = None,
    cancel_label: str = "❌ Отмена",
) -> list[list[InlineKeyboardButton]]:
    """Нижние ряды всех экранов: действие, «Задачи», «Меню».

    «Задачи» всегда в один тап, чтобы не возвращаться через главное меню.
    """
    rows: list[list[InlineKeyboardButton]] = []
    actions: list[InlineKeyboardButton] = []
    if back:
        actions.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=back))
    if cancel:
        actions.append(InlineKeyboardButton(text=cancel_label, callback_data=cancel))
    if actions:
        rows.append(actions)
    rows.append(
        [
            InlineKeyboardButton(text="📋 Задачи", callback_data="tasks:main"),
            InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
        ]
    )
    return rows


def _menu_rows(modules: Sequence[Module]) -> list[list[InlineKeyboardButton]]:
    grouped: dict[int, list[InlineKeyboardButton]] = defaultdict(list)
    for module in modules:
        for item in module.menus:
            grouped[item.row].append(
                InlineKeyboardButton(text=item.label, callback_data=item.callback)
            )
    grouped[999].append(
        InlineKeyboardButton(text="❓ Помощь", callback_data="menu:help")
    )
    return [grouped[row] for row in sorted(grouped)]


def main_menu_inline(modules: Sequence[Module]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=_menu_rows(modules))


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📋 Задачи", callback_data="tasks:main"),
                InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            ]
        ]
    )


def build_help_text(modules: Sequence[Module]) -> str:
    lines = ["❓ <b>Помощь</b>", ""]
    for module in modules:
        if module.help_text:
            lines.append(module.help_text.strip())
            lines.append("")
    lines.append("🏠 /menu — главное меню")
    lines.append("Бот отвечает только владельцу.")
    return "\n".join(lines)


async def render(event: Message | CallbackQuery, text: str, keyboard=None) -> None:
    """Показать/отредактировать сообщение одинаково для Message и CallbackQuery."""
    if isinstance(event, CallbackQuery):
        if event.message is None:
            return
        try:
            await event.message.edit_text(
                text,
                reply_markup=keyboard,
                disable_web_page_preview=True,
            )
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc):
                return
        await event.message.answer(
            text,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    else:
        await event.answer(
            text,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )


def build_ui_router(modules: Sequence[Module]) -> Router:
    router = Router(name="core-ui")
    help_text = build_help_text(modules)

    @router.message(CommandStart())
    async def cmd_start(message: Message, state: FSMContext) -> None:
        owner = await claim_owner(message.from_user.id)
        if message.from_user.id != owner:
            log.info("Игнорирую /start от %s", message.from_user.id)
            return
        await state.clear()
        if message.chat.type in {"group", "supergroup"}:
            await message.answer(
                "Я на связи.\n"
                "В General голосовые расшифровываются в текст.\n"
                "Транспорт — в теме «Транспорт», задачи и мероприятия — "
                "в теме «Календарь», кино — в теме «Кино».\n"
                "ID группы: /chatid"
            )
            return
        await message.answer(
            "Привет! Я Sundial.\n\n"
            "Выбери раздел в меню или напиши запрос, например:\n"
            "<code>Минск → Гомель 20.12</code>\n\n"
            "Бот отвечает только владельцу.",
            reply_markup=main_menu_reply_kb(),
        )

    @router.message(Command("menu"))
    async def cmd_menu(message: Message, state: FSMContext) -> None:
        if not await is_owner(message.from_user.id):
            return
        await state.clear()
        await message.answer(
            "🏠 <b>Главное меню</b>\n\nВыбери раздел:",
            reply_markup=main_menu_inline(modules),
        )

    @router.callback_query(F.data == "menu:main")
    async def cb_menu_main(callback: CallbackQuery) -> None:
        if not await is_owner(callback.from_user.id):
            return
        await callback.answer()
        await render(
            callback,
            "🏠 <b>Главное меню</b>\n\nВыбери раздел:",
            main_menu_inline(modules),
        )

    @router.callback_query(F.data == "menu:help")
    async def cb_menu_help(callback: CallbackQuery) -> None:
        if not await is_owner(callback.from_user.id):
            return
        await callback.answer()
        await render(callback, help_text, back_to_menu_kb())

    @router.message(F.text == "🏠 Меню")
    async def reply_menu(message: Message, state: FSMContext) -> None:
        if not await is_owner(message.from_user.id):
            return
        await state.clear()
        await message.answer(
            "🏠 <b>Главное меню</b>\n\nВыбери раздел:",
            reply_markup=main_menu_inline(modules),
        )

    @router.message(F.text == "❓ Помощь")
    async def reply_help(message: Message, state: FSMContext) -> None:
        if not await is_owner(message.from_user.id):
            return
        await state.clear()
        await message.answer(help_text, reply_markup=main_menu_reply_kb())

    @router.message(Command("chatid"))
    async def cmd_chatid(message: Message) -> None:
        if not await is_owner(message.from_user.id):
            return
        thread = message.message_thread_id
        forum = "да" if getattr(message.chat, "is_forum", False) else "нет"
        await message.answer(
            f"ID чата: <code>{message.chat.id}</code>\n"
            f"Тема: <code>{thread if thread is not None else '—'}</code>\n"
            f"Форум: {forum}"
        )

    return router
