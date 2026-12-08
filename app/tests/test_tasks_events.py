from __future__ import annotations

from datetime import date, datetime, time, timedelta

import aiosqlite
import pytest

from app.core import clock, db
from app.modules.tasks import google_tasks, service, storage
from app.modules.tasks.formatting import format_task_card, format_task_list
from app.modules.tasks.keyboards import (
    reminder_kb,
    task_card_kb,
    task_list_kb,
)
from app.modules.tasks.models import KIND_EVENT, REMOTE_CALENDAR, TaskDraft
from app.modules.tasks.parsing import (
    draft_from_json,
    parse_time_range,
)


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


@pytest.mark.asyncio
async def test_migrates_v010_schema_with_extra_columns(tmp_path, monkeypatch) -> None:
    path = tmp_path / "bot.db"
    async with aiosqlite.connect(path) as old:
        await old.executescript(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                remote_id TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                due_date TEXT,
                due_time TEXT,
                remind_before INTEGER NOT NULL DEFAULT 10,
                reminded_at REAL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            INSERT INTO tasks(user_id, remote_id, title, notes, due_date, due_time,
                              status, created_at, updated_at)
            VALUES (1, 'r1', 'Старая', '', '2026-12-09', '15:00', 'open', 1, 1);
            """
        )
        await old.commit()

    monkeypatch.setattr(db, "DB_PATH", path)
    await storage.init_db()

    old_task = await storage.get_task(1, 1)
    assert old_task is not None
    assert old_task.kind == "task"
    assert old_task.category == ""
    assert old_task.remote_kind == "tasks"

    created = await storage.create_task(
        1,
        "e1",
        "Ярмарка",
        "взять резюме",
        date(2026, 12, 10),
        time(10, 0),
        60,
        kind=KIND_EVENT,
        category="работа",
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
        remote_kind=REMOTE_CALENDAR,
    )
    assert created.is_event
    assert created.end_time == time(12, 0)
    assert created.category == "работа"
    assert created.remote_kind == REMOTE_CALENDAR


def test_draft_from_json_detects_event_and_category() -> None:
    draft = draft_from_json(
        {
            "kind": "event",
            "title": "Ярмарка вакансий",
            "category": "#Работа",
            "date": "2026-12-10",
            "time": "10:00",
            "end_date": "2026-12-10",
            "end_time": "12:00",
            "notes": "взять резюме",
        }
    )
    assert draft.is_event
    assert draft.category == "работа"
    assert draft.end_time == time(12, 0)

    plain = draft_from_json({"title": "Позвонить", "time": "15:00"})
    assert not plain.is_event
    assert plain.end_date is None


def test_draft_event_without_end_gets_one_hour() -> None:
    draft = draft_from_json(
        {
            "kind": "event",
            "title": "Встреча",
            "date": "2026-12-10",
            "time": "18:30",
        }
    )
    assert draft.is_event
    assert draft.end_date == date(2026, 12, 10)
    assert draft.end_time == time(19, 30)
    assert draft.remind_before == 60

    no_date = draft_from_json({"kind": "event", "title": "Без даты"})
    assert not no_date.is_event


def test_parse_time_range_variants() -> None:
    assert parse_time_range("10:00–12:00") == (time(10, 0), time(12, 0))
    assert parse_time_range("с 10 до 12") == (time(10, 0), time(12, 0))
    assert parse_time_range("10 до 12") is None
    assert parse_time_range("15:30") is None
    assert parse_time_range("25:00–26:00") is None


def test_event_category_with_space_round_trip() -> None:
    notes, category = google_tasks.parse_event_description(
        "#работа дом\nвзять резюме"
    )
    assert notes == "взять резюме"
    assert category == "работа дом"


@pytest.mark.asyncio
async def test_create_event_pushes_to_calendar(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    calls: dict[str, object] = {}

    async def create_event(title, notes, category, start, end, remind_before):
        calls["create"] = (title, notes, category, start, end, remind_before)
        return "e1"

    async def delete_event(event_id):
        calls["delete"] = event_id

    monkeypatch.setattr(google_tasks, "create_event", create_event)
    monkeypatch.setattr(google_tasks, "delete_event", delete_event)

    draft = TaskDraft(
        title="Ярмарка",
        due_date=date(2026, 12, 10),
        due_time=time(10, 0),
        notes="взять резюме",
        remind_before=60,
        kind=KIND_EVENT,
        category="работа",
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
    )
    task = await service.create_from_draft(1, draft)

    assert task.remote_id == "e1"
    assert task.is_event
    assert task.remote_kind == REMOTE_CALENDAR
    assert task.end_time == time(12, 0)
    assert calls["create"] == (
        "Ярмарка",
        "взять резюме",
        "работа",
        datetime(2026, 12, 10, 10, 0),
        datetime(2026, 12, 10, 12, 0),
        60,
    )


@pytest.mark.asyncio
async def test_sync_pulls_events_and_skips_old_completed_tasks(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    async def list_tasks():
        return [
            {
                "task_id": "old",
                "title": "Давно закрытая",
                "notes": "",
                "due": None,
                "completed": "2020-01-01T00:00:00.000Z",
                "status": "completed",
            }
        ]

    async def list_events(start, end):
        return [
            {
                "event_id": "e1",
                "title": "Ярмарка",
                "description": "#работа\nвзять резюме",
                "start": "2026-12-10T10:00",
                "end": "2026-12-10T12:00",
            }
        ]

    monkeypatch.setattr(google_tasks, "list_tasks", list_tasks)
    monkeypatch.setattr(google_tasks, "list_events", list_events)

    await service.sync(1)
    tasks = await storage.list_tasks(1, status=None)
    assert len(tasks) == 1
    assert tasks[0].is_event
    assert tasks[0].title == "Ярмарка"
    assert tasks[0].category == "работа"
    assert tasks[0].notes == "взять резюме"
    assert tasks[0].end_time == time(12, 0)


@pytest.mark.asyncio
async def test_today_includes_spanning_event(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    today = clock.today()
    await storage.create_task(
        1,
        "e1",
        "Конференция",
        "",
        today - timedelta(days=1),
        time(10, 0),
        0,
        kind=KIND_EVENT,
        end_date=today,
        end_time=time(18, 0),
        remote_kind=REMOTE_CALENDAR,
    )
    await storage.create_task(
        1,
        "t1",
        "Позвонить",
        "",
        today,
        time(15, 0),
        10,
    )
    await storage.create_task(
        1,
        "t2",
        "Завтра",
        "",
        today + timedelta(days=1),
        time(9, 0),
        10,
    )

    day = await storage.list_day(1, today)
    titles = [task.title for task in day]
    assert titles == ["Конференция", "Позвонить"]


@pytest.mark.asyncio
async def test_cleanup_removes_only_expired(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    today = clock.today()
    old_done = await storage.create_task(1, "r-old", "Старая", "", None, None)
    await storage.set_status(old_done.id, 1, "done")
    fresh_done = await storage.create_task(1, "r-new", "Свежая", "", None, None)
    await storage.set_status(fresh_done.id, 1, "done")
    old_event = await storage.create_task(
        1,
        "e-old",
        "Старое событие",
        "",
        today - timedelta(days=100),
        time(10, 0),
        0,
        kind=KIND_EVENT,
        end_date=today - timedelta(days=100),
        remote_kind=REMOTE_CALENDAR,
    )
    fresh_event = await storage.create_task(
        1,
        "e-new",
        "Новое событие",
        "",
        today - timedelta(days=5),
        time(10, 0),
        0,
        kind=KIND_EVENT,
        end_date=today - timedelta(days=5),
        remote_kind=REMOTE_CALENDAR,
    )

    conn = await db.connect()
    try:
        await conn.execute(
            "UPDATE tasks SET updated_at = ? WHERE id = ?",
            (datetime.now().timestamp() - 90 * 86400, old_done.id),
        )
        await conn.commit()
    finally:
        await conn.close()

    removed = await storage.cleanup(1, days=60)
    assert removed == 2
    remaining = {task.id for task in await storage.list_tasks(1, status=None)}
    assert remaining == {fresh_done.id, fresh_event.id}
    assert old_event.id not in remaining


@pytest.mark.asyncio
async def test_zero_reminder_is_preserved(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    task = await storage.create_task(
        1, "r1", "Без напоминания", "", None, None, 0
    )
    assert task.remind_before == 0
    await storage.set_remind_before(task.id, 1, 0)
    again = await storage.get_task(task.id, 1)
    assert again is not None and again.remind_before == 0


@pytest.mark.asyncio
async def test_event_time_edit_keeps_duration(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    async def update_event(*args, **kwargs):
        return None

    monkeypatch.setattr(google_tasks, "update_event", update_event)
    created = await storage.create_task(
        1,
        "e1",
        "Встреча",
        "",
        date(2026, 12, 10),
        time(10, 0),
        60,
        kind=KIND_EVENT,
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
        remote_kind=REMOTE_CALENDAR,
    )
    moved = await service.edit_due(created.id, 1, date(2026, 12, 10), time(14, 0))
    assert moved is not None
    assert moved.due_time == time(14, 0)
    assert moved.end_time == time(16, 0)

    ranged = await service.edit_event_time(created.id, 1, time(9, 0), time(11, 30))
    assert ranged is not None
    assert ranged.due_time == time(9, 0)
    assert ranged.end_time == time(11, 30)


@pytest.mark.asyncio
async def test_event_end_before_start_is_rejected(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    created = await storage.create_task(
        1,
        "e1",
        "Встреча",
        "",
        date(2026, 12, 10),
        time(10, 0),
        60,
        kind=KIND_EVENT,
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
        remote_kind=REMOTE_CALENDAR,
    )
    with pytest.raises(ValueError):
        await service.edit_end(created.id, 1, date(2026, 12, 10), time(9, 0))


@pytest.mark.asyncio
async def test_far_future_event_survives_sync(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    far = clock.today() + timedelta(days=200)
    created = await storage.create_task(
        1,
        "e1",
        "Далёкое событие",
        "",
        far,
        time(10, 0),
        60,
        kind=KIND_EVENT,
        end_date=far,
        end_time=time(12, 0),
        remote_kind=REMOTE_CALENDAR,
    )

    async def list_tasks():
        return []

    async def list_events(start, end):
        return []

    monkeypatch.setattr(google_tasks, "list_tasks", list_tasks)
    monkeypatch.setattr(google_tasks, "list_events", list_events)

    await service.sync(1)
    assert await storage.get_task(created.id, 1) is not None


def test_event_card_and_list_formatting() -> None:
    from app.modules.tasks.models import Task

    event = Task(
        id=1,
        user_id=1,
        remote_id="e1",
        title="Ярмарка",
        notes="взять резюме",
        due_date=date(2026, 12, 10),
        due_time=time(10, 0),
        remind_before=60,
        reminded_at=None,
        status="open",
        kind=KIND_EVENT,
        category="работа",
        end_date=date(2026, 12, 10),
        end_time=time(12, 0),
        remote_kind=REMOTE_CALENDAR,
    )
    card = format_task_card(event)
    assert "🎪" in card
    assert "10:00–12:00" in card
    assert "#работа" in card
    assert "1 ч" in card

    listing = format_task_list([event], title="Сегодня")
    assert "10:00–12:00" in listing
    assert "🎪" in listing
    assert "#работа" in listing

    callbacks = _callbacks(task_card_kb(1, "today", False, True))
    assert "task:done:1:today" not in callbacks
    assert "task:edit:1:today" in callbacks
    assert "task:resched:1:today" in callbacks

    assert "task:remind:1:today:2880" in _callbacks(reminder_kb(1, "today", True))
    assert "task:remind:1:today:5" in _callbacks(reminder_kb(1, "today", False))

    list_callbacks = _callbacks(task_list_kb([event], "today"))
    assert "task:done:1:today" not in list_callbacks
    assert "task:card:1:today" in list_callbacks
