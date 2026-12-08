"""Ручной e2e-прогон бота без Telegram.

Запуск:
    .venv\\Scripts\\python.exe -m app.tests.manual_e2e

Использует временную БД и мок-сессию Telegram. Сетевые запросы к источникам
билетов реальные, поэтому нужен интернет.
"""

from __future__ import annotations

import asyncio
import tempfile
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.methods import (
    AnswerCallbackQuery,
    DeleteMessage,
    EditMessageReplyMarkup,
    EditMessageText,
    GetMe,
    SendMessage,
)
from aiogram.types import (
    CallbackQuery,
    Chat,
    InlineKeyboardMarkup,
    Message,
    Update,
    User,
)

from app.core import db as core_db
from app.core.config import settings
from app.core.ui import build_ui_router
from app.modules import transport
from app.modules.transport import storage
from app.modules.transport.models import SeatOption, Trip

OWNER_ID = settings.owner_id or 1837897327


class MockSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[object] = []
        self._message_id = 100

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, GetMe):
            return User(id=1, is_bot=True, first_name="TestBot", username="test_bot")
        if isinstance(method, (SendMessage, EditMessageText)):
            self._message_id += 1
            chat_id = int(getattr(method, "chat_id", OWNER_ID))
            reply_markup = getattr(method, "reply_markup", None)
            if not isinstance(reply_markup, InlineKeyboardMarkup):
                reply_markup = None
            return Message(
                message_id=self._message_id,
                date=datetime.now(),
                chat=Chat(id=chat_id, type="private"),
                text=getattr(method, "text", "") or "",
                reply_markup=reply_markup,
            ).as_(bot)
        if isinstance(method, (AnswerCallbackQuery, DeleteMessage, EditMessageReplyMarkup)):
            return True
        return True

    async def close(self) -> None:
        return None

    async def stream_content(self, *args, **kwargs):
        if False:
            yield b""


def last_bot_method(session: MockSession):
    for method in reversed(session.calls):
        if isinstance(method, (SendMessage, EditMessageText)):
            return method
    return None


def callbacks(method) -> list[str]:
    keyboard = getattr(method, "reply_markup", None)
    if keyboard is None or not hasattr(keyboard, "inline_keyboard"):
        return []
    return [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if getattr(button, "callback_data", None)
    ]


def as_message(method) -> Message:
    return Message(
        message_id=int(getattr(method, "message_id", 1)),
        date=datetime.now(),
        chat=Chat(id=int(getattr(method, "chat_id", OWNER_ID)), type="private"),
        text=getattr(method, "text", "") or "",
        reply_markup=getattr(method, "reply_markup", None),
    )


async def main() -> None:
    db_path = Path(tempfile.gettempdir()) / "sundial_e2e.db"
    if db_path.exists():
        db_path.unlink()
    core_db.DB_PATH = db_path
    await core_db.init_core()
    await storage.init_db()

    session = MockSession()
    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(build_ui_router((transport.module,)))
    dp.include_router(transport.module.router)

    chat = Chat(id=OWNER_ID, type="private")
    user = User(id=OWNER_ID, is_bot=False, first_name="Test", username="test")
    sequence = 0

    async def send_text(text: str):
        nonlocal sequence
        sequence += 1
        update = Update(
            update_id=sequence,
            message=Message(
                message_id=sequence,
                date=datetime.now(),
                chat=chat,
                from_user=user,
                text=text,
            ),
        )
        await dp.feed_update(bot, update)
        return last_bot_method(session)

    async def send_callback(data: str, source):
        nonlocal sequence
        sequence += 1
        update = Update(
            update_id=sequence,
            callback_query=CallbackQuery(
                id=str(sequence),
                from_user=user,
                chat_instance="test",
                message=as_message(source),
                data=data,
            ),
        )
        await dp.feed_update(bot, update)
        return last_bot_method(session)

    step = await send_text("/start")
    print("START:", step.text[:80].replace("\n", " | "))
    print("REPLY BUTTONS:", [b.text for row in step.reply_markup.keyboard for b in row])

    step = await send_text("/menu")
    print("MENU:", step.text[:80].replace("\n", " | "))
    print("MENU CALLBACKS:", callbacks(step))

    step = await send_callback("menu:transport", step)
    print("TRANSPORT MENU:", step.text[:80].replace("\n", " | "))
    print("TRANSPORT MENU CALLBACKS:", callbacks(step))

    step = await send_callback("menu:main", step)
    print("MAIN AGAIN:", step.text[:80].replace("\n", " | "))

    step = await send_text("/transport_bus Минск")
    print("BUS PARTIAL:", step.text[:140].replace("\n", " | "))
    print("BUS PARTIAL CALLBACKS:", callbacks(step)[:6])

    step = await send_callback("menu:main", step)
    step = await send_callback("menu:transport", step)
    step = await send_callback("menu:hint", step)
    print("HINT:", step.text[:160].replace("\n", " | "))

    step = await send_text("/stop")
    print("OLD STOP:", step.text[:80].replace("\n", " | "))

    step = await send_text("/transport_train Минск Полоцк 2026-12-09")
    print("TRAIN CMD:", step.text[:160].replace("\n", " | "))
    print("TRAIN CMD CALLBACKS:", callbacks(step)[:5])

    step = await send_text("/transport_bus Минск Полоцк 2026-12-09")
    print("BUS CMD:", step.text[:160].replace("\n", " | "))

    step = await send_text("/transport_search")
    if "search_new" in callbacks(step):
        step = await send_callback("search_new", step)
    print("FROM:", step.text[:80].replace("\n", " | "))
    print("FROM CALLBACKS:", callbacks(step))

    step = await send_callback("city_from:Минск", step)
    print("TO:", step.text[:80].replace("\n", " | "))
    print("TO CALLBACKS:", callbacks(step))

    step = await send_callback("city_to:Полоцк", step)
    print("DATE:", step.text[:80].replace("\n", " | "))
    print("DATE CALLBACKS:", callbacks(step)[:6], "...")

    step = await send_callback("cal:day:2026-12-09", step)
    print("TRANSPORT:", step.text[:80].replace("\n", " | "))
    print("TRANSPORT CALLBACKS:", callbacks(step))

    step = await send_callback("transport:train", step)
    print("RESULTS:", step.text[:220].replace("\n", " | "))
    result_callbacks = callbacks(step)
    print("RESULT CALLBACKS:", result_callbacks[:10], "...")

    transfer = next((cb for cb in result_callbacks if cb.startswith("transfer:")), None)
    if transfer is None:
        print("NO TRANSFER BUTTON")
        return
    print("TRANSFER BUTTON:", transfer)

    step = await send_callback(transfer, step)
    print("CONFIRM:", step.text[:120].replace("\n", " | "))
    print("CONFIRM CALLBACKS:", callbacks(step))

    go = next((cb for cb in callbacks(step) if cb.startswith("transfer_go:")), None)
    if go is None:
        print("NO TRANSFER GO BUTTON")
        return

    step = await send_callback(go, step)
    print("TRANSFER RESULTS LEN:", len(step.text))
    print("TRANSFER RESULTS:", step.text[:500].replace("\n", " | "))
    print("TRANSFER CALLBACKS:", callbacks(step))

    flow_date = next((cb for cb in callbacks(step) if cb == "flow_date"), None)
    if flow_date:
        step = await send_callback(flow_date, step)
        print("FLOW DATE:", step.text[:100].replace("\n", " | "))
        print("FLOW DATE CALLBACKS:", callbacks(step)[:8])

    departure = datetime(2026, 12, 9, 8, 0)
    sold_out = Trip(
        source="pass_rw",
        transport="train",
        from_city="Минск",
        to_city="Слоним",
        departure=departure,
        arrival=departure + timedelta(hours=3),
        duration=timedelta(hours=3),
        carrier="БЖД",
        options=[
            SeatOption(
                label="Плацкарт",
                seats=0,
                price=Decimal("10"),
                currency="BYN",
            )
        ],
        buy_url="https://pass.rw.by/",
        trip_key="sold-1",
        trip_number="123",
    )
    await storage.save_search(
        "watchtest",
        [sold_out],
        {
            "from_city": "Минск",
            "to_city": "Слоним",
            "date": "2026-12-09",
            "transport": "train",
            "errors": {},
        },
    )
    await send_callback("watch_all:watchtest", step)
    watches = await storage.list_watches(OWNER_ID)
    print("WATCH ALL COUNT:", len(watches))
    print("WATCH ALL LABELS:", [watch["label"] for watch in watches])

    await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
