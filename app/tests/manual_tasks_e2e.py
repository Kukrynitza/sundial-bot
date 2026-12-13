"""Ручной e2e задач без Telegram и без реальных Gemini/Google Tasks.

Запуск:
    .venv\\Scripts\\python.exe -m app.tests.manual_tasks_e2e
"""

from __future__ import annotations

import asyncio
import tempfile
from datetime import date, datetime, time
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from app.core import db as core_db
from app.core.config import settings
from app.core.ui import build_ui_router
from app.modules import tasks
from app.modules.tasks import ai as tasks_ai
from app.modules.tasks import google_tasks
from app.modules.tasks.models import KIND_EVENT, TaskDraft
from app.tests.manual_e2e import (
    OWNER_ID,
    MockSession,
    as_message,
    last_bot_method,
)


async def main() -> None:
    db_path = Path(tempfile.gettempdir()) / "sundial_tasks_e2e.db"
    if db_path.exists():
        db_path.unlink()
    core_db.DB_PATH = db_path
    await core_db.init_core()
    await tasks.storage.init_db()

    remote: dict[str, dict] = {}
    events: dict[str, dict] = {}

    async def fake_extract(text: str) -> TaskDraft:
        if "ярмарка" in text.lower():
            return TaskDraft(
                title="Ярмарка вакансий",
                due_date=date(2026, 12, 12),
                due_time=time(10, 0),
                notes="взять резюме",
                remind_before=60,
                kind=KIND_EVENT,
                category="работа",
                end_date=date(2026, 12, 12),
                end_time=time(12, 0),
            )
        return TaskDraft(
            title="Созвон с врачом",
            due_date=date(2026, 12, 9),
            due_time=time(15, 0),
            notes="взять анализы",
            remind_before=10,
        )

    async def fake_create(title, notes, due_date):
        remote["r1"] = {
            "task_id": "r1",
            "title": title,
            "notes": notes,
            "due": f"{due_date.isoformat()}T00:00:00.000Z" if due_date else None,
            "status": "needsAction",
        }
        return "r1"

    async def fake_update(task_id, title, notes, due_date):
        remote[task_id].update(
            {
                "title": title,
                "notes": notes,
                "due": f"{due_date.isoformat()}T00:00:00.000Z" if due_date else None,
            }
        )

    async def fake_close(task_id):
        remote[task_id]["status"] = "completed"

    async def fake_reopen(task_id):
        remote[task_id]["status"] = "needsAction"

    async def fake_delete(task_id):
        remote.pop(task_id, None)

    async def fake_list():
        return list(remote.values())

    async def fake_create_event(
        title, notes, category, start, end, remind_before, recurrence=""
    ):
        description = (f"#{category}\n" if category else "") + notes
        events["e1"] = {
            "event_id": "e1",
            "title": title,
            "description": description,
            "start": start.strftime("%Y-%m-%dT%H:%M"),
            "end": end.strftime("%Y-%m-%dT%H:%M"),
            "recurrence": recurrence,
        }
        return "e1"

    async def fake_update_event(
        event_id,
        title,
        notes,
        category,
        start,
        end,
        remind_before,
        recurrence="",
        was_recurring=False,
    ):
        await fake_create_event(
            title, notes, category, start, end, remind_before, recurrence
        )

    async def fake_delete_event(event_id):
        events.pop(event_id, None)

    async def fake_list_events(start, end):
        return list(events.values())

    tasks_ai.extract_from_text = fake_extract  # type: ignore[assignment]
    google_tasks.create_task = fake_create  # type: ignore[assignment]
    google_tasks.update_task = fake_update  # type: ignore[assignment]
    google_tasks.close_task = fake_close  # type: ignore[assignment]
    google_tasks.reopen_task = fake_reopen  # type: ignore[assignment]
    google_tasks.delete_task = fake_delete  # type: ignore[assignment]
    google_tasks.list_tasks = fake_list  # type: ignore[assignment]
    google_tasks.create_event = fake_create_event  # type: ignore[assignment]
    google_tasks.update_event = fake_update_event  # type: ignore[assignment]
    google_tasks.delete_event = fake_delete_event  # type: ignore[assignment]
    google_tasks.list_events = fake_list_events  # type: ignore[assignment]

    session = MockSession()
    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(build_ui_router((tasks.module,)))
    dp.include_router(tasks.module.router)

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

    step = await send_text("/tasks")
    print("MENU:", step.text[:80].replace("\n", " | "))

    step = await send_callback("tasks:add", step)
    print("ADD:", step.text[:100].replace("\n", " | "))

    step = await send_text("завтра в 15:00 созвон с врачом")
    print("DRAFT:", step.text[:180].replace("\n", " | "))

    step = await send_callback("draft:rewrite", step)
    print("REWRITE PROMPT:", step.text.replace("\n", " | ")[:140])
    step = await send_text("послезавтра в 12:00 купить билеты")
    print("REWRITE DRAFT:", step.text[:180].replace("\n", " | "))

    step = await send_callback("draft:save", step)
    print("SAVED:", step.text[:180].replace("\n", " | "))

    step = await send_callback("task:done:1:today", step)
    print("AFTER DONE:", step.text[:180].replace("\n", " | "))
    print("REMOTE STATUS:", remote.get("r1", {}).get("status"))

    step = await send_callback("tasks:add", step)
    step = await send_text("в субботу с 10 до 12 ярмарка вакансий, работа")
    print("EVENT DRAFT:", step.text[:200].replace("\n", " | "))
    step = await send_callback("draft:field:repeat", step)
    step = await send_callback("draft:repeat:daily", step)
    print("REPEAT DRAFT:", step.text[:200].replace("\n", " | "))
    step = await send_callback("draft:save", step)
    print("EVENT SAVED:", step.text[:200].replace("\n", " | "))
    print("CALENDAR:", events.get("e1"))
    print(
        "EVENT BUTTONS:",
        [
            button.text
            for row in (step.reply_markup.inline_keyboard if step.reply_markup else [])
            for button in row
        ],
    )

    step = await send_callback("task:resched:2:today", step)
    print("RESCHED:", step.text.replace("\n", " | ")[:120])
    step = await send_callback("task:resched:2:today:plus1", step)
    print("RESCHED APPLIED:", step.text.replace("\n", " | ")[:160])

    step = await send_callback("task:card:2:today", step)
    step = await send_callback("task:field:time:2:today", step)
    print("TIME PROMPT:", step.text)
    step = await send_text("14:00–16:00")
    print("TIME RANGE:", step.text.replace("\n", " | ")[:160])

    step = await send_callback("task:edit:2:today", step)
    step = await send_callback("task:field:end:2:today", step)
    step = await send_text("13:00")
    print("BAD END:", step.text.replace("\n", " | ")[:160])

    step = await send_callback("task:card:2:today", step)
    step = await send_callback("task:field:kind:2:today", step)
    print("KIND MENU:", step.text.replace("\n", " | ")[:120])
    step = await send_callback("task:setkind:task:2:today", step)
    print("NOW TASK:", step.text.replace("\n", " | ")[:160])

    await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
