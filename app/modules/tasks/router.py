from __future__ import annotations

import html
import logging
import re
from datetime import date, datetime, time, timedelta
from io import BytesIO

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.core import clock, db as core_db, topics
from app.core.config import settings
from app.core.owner import is_owner
from app.core.ui import main_menu_reply_kb, render

from . import ai, google_tasks, hosting, service, storage
from .formatting import (
    format_draft,
    format_task_card,
    format_task_list,
    recurrence_label,
    split_text,
)
from .keyboards import (
    back_to_tasks_kb,
    confirm_delete_kb,
    draft_edit_kb,
    draft_kb,
    draft_reminder_kb,
    edit_kb,
    hosting_kb,
    kind_kb,
    recurrence_kb,
    reminder_kb,
    reschedule_kb,
    task_card_kb,
    task_list_kb,
    tasks_menu_kb,
)
from .models import KIND_EVENT, KIND_TASK, TaskDraft
from .parsing import (
    normalize_category,
    parse_date_text,
    parse_time_range,
    parse_time_text,
    parse_time_text_without_date,
)

log = logging.getLogger(__name__)
router = Router(name="tasks")

MENU_TEXTS = {"📋 Задачи", "✅ Задачи"}
VIEWS = {"inbox", "today", "week", "done", "past"}


class TaskStates(StatesGroup):
    waiting_text = State()
    edit_field = State()
    pick_date = State()
    rewrite = State()


def _payload(draft: TaskDraft) -> dict:
    return {
        "title": draft.title,
        "date": draft.due_date.isoformat() if draft.due_date else None,
        "time": draft.due_time.strftime("%H:%M") if draft.due_time else None,
        "end_date": draft.end_date.isoformat() if draft.end_date else None,
        "end_time": draft.end_time.strftime("%H:%M") if draft.end_time else None,
        "notes": draft.notes,
        "remind_before": draft.remind_before,
        "kind": draft.kind,
        "category": draft.category,
        "recurrence": draft.recurrence,
    }


def _from_payload(data: dict) -> TaskDraft:
    due_date = None
    if data.get("date"):
        try:
            due_date = date.fromisoformat(str(data["date"]))
        except ValueError:
            pass
    due_time = None
    if data.get("time"):
        try:
            due_time = time.fromisoformat(str(data["time"]))
        except ValueError:
            pass
    end_date = None
    if data.get("end_date"):
        try:
            end_date = date.fromisoformat(str(data["end_date"]))
        except ValueError:
            pass
    end_time = None
    if data.get("end_time"):
        try:
            end_time = time.fromisoformat(str(data["end_time"]))
        except ValueError:
            pass
    remind_before = data.get("remind_before")
    kind = str(data.get("kind") or KIND_TASK)
    if kind not in {KIND_TASK, KIND_EVENT}:
        kind = KIND_TASK
    return TaskDraft(
        title=str(data.get("title") or "Задача"),
        due_date=due_date,
        due_time=due_time,
        notes=str(data.get("notes") or ""),
        remind_before=int(remind_before) if isinstance(remind_before, int) else 10,
        kind=kind,
        category=str(data.get("category") or ""),
        end_date=end_date,
        end_time=end_time,
        recurrence=str(data.get("recurrence") or ""),
    )


async def _allowed(event: Message | CallbackQuery) -> bool:
    return await is_owner(event.from_user.id)


async def _save_draft(state: FSMContext, draft: TaskDraft) -> None:
    if draft.due_time is not None and draft.due_date is None:
        draft.due_date = clock.today()
    if not draft.is_event and draft.due_time is None:
        draft.remind_before = 0
    await state.set_state(None)
    await state.update_data(draft=_payload(draft))


async def _load_draft(state: FSMContext) -> TaskDraft | None:
    data = await state.get_data()
    payload = data.get("draft")
    if not isinstance(payload, dict):
        return None
    return _from_payload(payload)


def _error(exc: Exception) -> str:
    return html.escape(str(exc))


def _as_event(draft: TaskDraft) -> TaskDraft:
    if draft.due_date is None:
        draft.due_date = clock.today()
    if draft.due_time is None:
        draft.due_time = time(9, 0)
    start = datetime.combine(draft.due_date, draft.due_time)
    end = datetime.combine(
        draft.end_date or draft.due_date,
        draft.end_time or draft.due_time,
    )
    if end <= start:
        end = start + timedelta(hours=1)
    draft.kind = KIND_EVENT
    draft.end_date = end.date()
    draft.end_time = end.time()
    if draft.remind_before == 0:
        draft.remind_before = 60
    return draft


def _as_task(draft: TaskDraft) -> TaskDraft:
    draft.kind = KIND_TASK
    draft.end_date = None
    draft.end_time = None
    draft.recurrence = ""
    return draft


async def _show_menu(event: Message | CallbackQuery) -> None:
    await render(
        event,
        "📋 <b>Задачи</b>\n\n"
        "Голосом или текстом добавь задачу. "
        "Если назвать период — «завтра с 10 до 12 ярмарка» — "
        "получится мероприятие в календаре.",
        tasks_menu_kb(),
    )


async def _load_view(user_id: int, view: str):
    if view == "inbox":
        return await service.list_inbox(user_id)
    if view == "week":
        return await service.list_upcoming(user_id)
    if view == "done":
        return await service.list_done(user_id)
    if view == "past":
        return await service.list_past(user_id)
    return await service.list_today(user_id)


def _view_title(view: str) -> tuple[str, str]:
    if view == "inbox":
        return "Входящие", "Входящих задач нет."
    if view == "week":
        return "Ближайшие 7 дней", "На неделю задач нет."
    if view == "done":
        return "Выполненные", "Выполненных задач нет."
    if view == "past":
        return "Прошедшие мероприятия", "Прошедших мероприятий нет."
    return "Сегодня", "На сегодня задач нет."


async def _show_view(event: Message | CallbackQuery, user_id: int, view: str) -> None:
    view = view if view in VIEWS else "today"
    try:
        tasks = await _load_view(user_id, view)
    except google_tasks.GoogleTasksError as exc:
        await render(
            event,
            f"Не удалось синхронизировать задачи: {_error(exc)}",
            back_to_tasks_kb(view),
        )
        return

    title, empty = _view_title(view)
    keyboard = task_list_kb(tasks, view)
    await render(
        event,
        format_task_list(tasks, title=title, empty=empty),
        keyboard,
    )


async def _show_card(
    event: Message | CallbackQuery,
    task_id: int,
    user_id: int,
    view: str,
) -> None:
    task = await service.get_task(task_id, user_id)
    if task is None:
        await render(event, "Задача не найдена.", back_to_tasks_kb(view))
        return
    await render(
        event,
        format_task_card(task),
        task_card_kb(task.id, view, task.is_done, task.is_event),
    )


@router.message(Command("tasks"))
async def cmd_tasks(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_menu(message)


@router.message(Command("tasks_add"))
async def cmd_tasks_add(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await state.set_state(TaskStates.waiting_text)
    await message.answer(
        "➕ <b>Новая запись</b>\n\n"
        "Напиши текстом или отправь голосовое, например:\n"
        "<code>завтра в 15:00 созвон с врачом</code>\n"
        "А с периодом получится мероприятие:\n"
        "<code>в субботу с 10 до 12 ярмарка вакансий, работа</code>",
        reply_markup=main_menu_reply_kb(),
    )


@router.message(Command("tasks_today"))
async def cmd_tasks_today(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_view(message, message.from_user.id, "today")


@router.message(Command("tasks_week"))
async def cmd_tasks_week(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_view(message, message.from_user.id, "week")


@router.message(Command("tasks_inbox"))
async def cmd_tasks_inbox(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_view(message, message.from_user.id, "inbox")


@router.message(F.text.in_(MENU_TEXTS))
async def reply_tasks(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_menu(message)


@router.message(Command("hosting"))
async def cmd_hosting(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    parts = (message.text or "").split(maxsplit=1)
    try:
        task = await hosting.get_task(message.from_user.id)
        if task is None:
            task = await hosting.ensure(message.from_user.id)
    except Exception:
        log.exception("Не удалось получить задачу продления")
        await message.answer("Не смог подготовить задачу продления.")
        return

    if len(parts) == 2 and task is not None:
        ok, new_date = _parse_date_input(parts[1])
        if not ok or new_date is None:
            await message.answer("Не понял дату. Напиши, например: /hosting 17.12")
            return
        try:
            if task.remote_id:
                await google_tasks.update_task(
                    task.remote_id,
                    hosting.TITLE,
                    hosting.notes(),
                    new_date,
                )
            await storage.set_due(task.id, message.from_user.id, new_date, None)
            await storage.set_status(task.id, message.from_user.id, "open")
            await core_db.set_kv(hosting.KV_NOTIFIED, "")
            task = await hosting.get_task(message.from_user.id)
        except Exception:
            log.exception("Не удалось перенести продление")
            await message.answer("Не смог обновить дату продления.")
            return

    if task is None:
        await message.answer("Задача продления не создана.")
        return
    await message.answer(
        hosting.status_text(task),
        reply_markup=hosting_kb(hosting.link()),
    )


@router.callback_query(F.data == "hosting:done")
async def cb_hosting_done(callback: CallbackQuery) -> None:
    if not await _allowed(callback):
        return
    try:
        task = await hosting.advance(callback.from_user.id, hosting.repeat_days())
    except Exception:
        log.exception("Не удалось продлить")
        await callback.answer("Не удалось продлить", show_alert=True)
        return
    await callback.answer("Продлено")
    if task is None:
        return
    await render(
        callback,
        hosting.status_text(task),
        hosting_kb(hosting.link()),
    )


@router.callback_query(F.data == "hosting:plus1")
async def cb_hosting_plus1(callback: CallbackQuery) -> None:
    if not await _allowed(callback):
        return
    try:
        task = await hosting.advance(callback.from_user.id, 1)
    except Exception:
        log.exception("Не удалось отложить")
        await callback.answer("Не удалось отложить", show_alert=True)
        return
    await callback.answer("+1 день")
    if task is None:
        return
    await render(
        callback,
        hosting.status_text(task),
        hosting_kb(hosting.link()),
    )


@router.callback_query(F.data == "menu:tasks")
async def cb_menu_tasks(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await _show_menu(callback)


@router.callback_query(F.data == "tasks:main")
async def cb_tasks_main(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await _show_menu(callback)


@router.callback_query(F.data == "tasks:add")
async def cb_tasks_add(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await state.set_state(TaskStates.waiting_text)
    await render(
        callback,
        "➕ <b>Новая запись</b>\n\n"
        "Напиши текстом или отправь голосовое, например:\n"
        "<code>завтра в 15:00 созвон с врачом</code>\n"
        "А с периодом получится мероприятие:\n"
        "<code>в субботу с 10 до 12 ярмарка вакансий, работа</code>",
        None,
    )


@router.callback_query(F.data.in_({f"tasks:{view}" for view in VIEWS}))
async def cb_tasks_view(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 2:
        return
    view = parts[1]
    if view not in VIEWS:
        return
    await callback.answer()
    await state.clear()
    await _show_view(callback, callback.from_user.id, view)


# --- voice and text input -------------------------------------------------


@router.message(F.voice, ~StateFilter(TaskStates.edit_field, TaskStates.rewrite))
async def handle_voice(message: Message, state: FSMContext) -> None:
    if not await _allowed(message) or message.voice is None or message.bot is None:
        return

    if message.chat.type != "private":
        if not topics.enabled() or message.chat.id != settings.group_chat_id:
            return
        kind = topics.classify(message.message_thread_id)
        if kind == topics.TRANSPORT:
            return
        if kind == topics.GENERAL:
            await _transcribe(message)
            return

    await state.clear()
    status = await message.answer("🎤 Распознаю задачу…")
    try:
        buffer = BytesIO()
        await message.bot.download(message.voice, destination=buffer)
        draft = await ai.extract_from_audio(
            buffer.getvalue(),
            message.voice.mime_type or "audio/ogg",
        )
    except ai.AiError as exc:
        await status.edit_text(
            f"Не смог распознать: {_error(exc)}\n\n"
            "Напиши задачу текстом или попробуй ещё раз."
        )
        return
    except Exception:
        log.exception("Ошибка голосового распознавания")
        await status.edit_text("Не смог скачать голосовое. Напиши задачу текстом.")
        return

    await _save_draft(state, draft)
    await status.edit_text(format_draft(draft), reply_markup=draft_kb())


async def _transcribe(message: Message) -> None:
    if message.voice is None or message.bot is None:
        return
    status = await message.answer("🎤 Расшифровываю…")
    try:
        buffer = BytesIO()
        await message.bot.download(message.voice, destination=buffer)
        text = await ai.transcribe_audio(
            buffer.getvalue(),
            message.voice.mime_type or "audio/ogg",
        )
    except ai.AiError as exc:
        await status.edit_text(f"Не смог расшифровать: {_error(exc)}")
        return
    except Exception:
        log.exception("Ошибка расшифровки голосового")
        await status.edit_text("Не смог скачать голосовое.")
        return

    chunks = split_text(text)
    if not chunks:
        await status.edit_text("Пустая расшифровка.")
        return

    try:
        await status.edit_text(chunks[0], parse_mode=None)
    except Exception:
        log.exception("Не удалось показать расшифровку")
        return
    for chunk in chunks[1:]:
        await message.answer(chunk, parse_mode=None)


@router.message(TaskStates.waiting_text, F.text, ~F.text.startswith("/"))
async def handle_task_text(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    text = (message.text or "").strip()
    if not text:
        return
    status = await message.answer("Разбираю задачу…")
    try:
        draft = await ai.extract_from_text(text)
    except ai.AiError as exc:
        draft = TaskDraft(title=text, notes="", remind_before=10)
        await _save_draft(state, draft)
        await status.edit_text(
            format_draft(draft) + f"\n\n⚠️ {_error(exc)}",
            reply_markup=draft_kb(),
        )
        return

    await _save_draft(state, draft)
    await status.edit_text(format_draft(draft), reply_markup=draft_kb())


# --- drafts ---------------------------------------------------------------


@router.callback_query(F.data == "draft:save")
async def cb_draft_save(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся, начни заново", show_alert=True)
        return
    try:
        task = await service.create_from_draft(callback.from_user.id, draft)
    except google_tasks.GoogleTasksError as exc:
        await callback.answer()
        await render(callback, f"Не смог сохранить: {_error(exc)}", draft_kb())
        return
    except Exception:
        log.exception("Ошибка сохранения задачи")
        await callback.answer()
        await render(callback, "Не смог сохранить задачу.", draft_kb())
        return

    await callback.answer("Сохранено")
    await state.clear()
    view = "today" if task.due_date else "inbox"
    where = (
        "✅ Сохранено в Google Calendar."
        if task.is_event
        else "✅ Сохранено в Google Tasks."
    )
    await render(
        callback,
        format_task_card(task) + f"\n\n{where}",
        task_card_kb(task.id, view, task.is_done, task.is_event),
    )


@router.callback_query(F.data == "draft:edit")
async def cb_draft_edit(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    await callback.answer()
    await render(callback, "Что изменить?", draft_edit_kb(
        draft.is_event, draft.due_time is not None
    ))


@router.callback_query(F.data == "draft:kind")
async def cb_draft_kind(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    if draft.is_event:
        _as_task(draft)
        await callback.answer("Теперь задача")
    else:
        _as_event(draft)
        await callback.answer("Теперь мероприятие")
    await _save_draft(state, draft)
    await render(callback, format_draft(draft), draft_kb())


@router.callback_query(F.data == "draft:rewrite")
async def cb_draft_rewrite(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    await callback.answer()
    await state.set_state(TaskStates.rewrite)
    await render(
        callback,
        "🎤 <b>Перезапись</b>\n\n"
        "Продиктуй или напиши задачу заново одним сообщением. "
        "Старый черновик заменится новым.",
        None,
    )


@router.message(TaskStates.rewrite, F.voice)
async def handle_rewrite_voice(message: Message, state: FSMContext) -> None:
    if not await _allowed(message) or message.voice is None or message.bot is None:
        return
    old = await _load_draft(state)
    if old is None:
        await state.clear()
        await message.answer("Черновик потерялся, начни заново.")
        return
    status = await message.answer("🎤 Разбираю заново…")
    try:
        buffer = BytesIO()
        await message.bot.download(message.voice, destination=buffer)
        draft = await ai.extract_from_audio(
            buffer.getvalue(),
            message.voice.mime_type or "audio/ogg",
        )
    except ai.AiError as exc:
        await status.edit_text(
            f"Не смог разобрать: {_error(exc)}\n\nСкажи ещё раз или напиши."
        )
        return
    except Exception:
        log.exception("Ошибка перезаписи голосом")
        await status.edit_text("Не смог скачать голосовое. Скажи ещё раз или напиши.")
        return

    draft = _merge_rewrite(old, draft)
    await _save_draft(state, draft)
    await status.edit_text(format_draft(draft), reply_markup=draft_kb())


@router.message(TaskStates.rewrite, F.text, ~F.text.startswith("/"))
async def handle_rewrite_text(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    text = (message.text or "").strip()
    if not text:
        return
    old = await _load_draft(state)
    if old is None:
        await state.clear()
        await message.answer("Черновик потерялся, начни заново.")
        return
    status = await message.answer("Разбираю заново…")
    try:
        draft = await ai.extract_from_text(text)
    except ai.AiError as exc:
        await status.edit_text(
            f"Не смог разобрать: {_error(exc)}\n\nСкажи ещё раз или напиши."
        )
        return

    draft = _merge_rewrite(old, draft)
    await _save_draft(state, draft)
    await status.edit_text(format_draft(draft), reply_markup=draft_kb())


def _merge_rewrite(old: TaskDraft, new: TaskDraft) -> TaskDraft:
    if not new.category and old.category:
        new.category = old.category
    if not new.recurrence and old.recurrence:
        new.recurrence = old.recurrence
    if new.due_time is None:
        new.remind_before = 0
    elif old.due_time is not None:
        new.remind_before = old.remind_before
    return new


@router.callback_query(F.data.startswith("draft:repeat:"))
async def cb_draft_repeat(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 3:
        return
    code = parts[2]
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    if not draft.is_event:
        await callback.answer("Повтор есть только у мероприятия", show_alert=True)
        return
    if code == "custom":
        await callback.answer()
        await state.set_state(TaskStates.edit_field)
        await state.update_data(mode="draft", field="repeat")
        await render(
            callback,
            "🔁 Через сколько дней повторять? Напиши число, например 4.",
            None,
        )
        return
    draft.recurrence = "" if code == "none" else code
    await _save_draft(state, draft)
    await callback.answer("Готово")
    await render(callback, format_draft(draft), draft_kb())


@router.callback_query(F.data == "draft:back")
async def cb_draft_back(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    await callback.answer()
    await render(callback, format_draft(draft), draft_kb())


@router.callback_query(F.data == "draft:cancel")
async def cb_draft_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer("Отменено")
    await state.clear()
    await render(callback, "Отменено.", back_to_tasks_kb("today"))


@router.callback_query(F.data.startswith("draft:field:"))
async def cb_draft_field(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    field = callback.data.split(":")[2]
    if field not in {
        "title",
        "date",
        "time",
        "end",
        "notes",
        "category",
        "reminder",
        "repeat",
    }:
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    if field == "repeat":
        await callback.answer()
        await render(callback, "🔁 Как повторять?", recurrence_kb())
        return
    if field == "reminder":
        if draft.due_time is None:
            await callback.answer("Сначала задай время", show_alert=True)
            return
        await callback.answer()
        await render(
            callback,
            "⏰ За сколько напомнить?",
            draft_reminder_kb(draft.is_event),
        )
        return
    await callback.answer()
    await state.set_state(TaskStates.edit_field)
    await state.update_data(mode="draft", field=field)
    prompt = (
        await _category_prompt(callback.from_user.id)
        if field == "category"
        else _edit_prompt(field, draft.is_event, _current_for(field, draft))
    )
    await render(callback, prompt, None)


@router.callback_query(F.data.startswith("draft:remind:"))
async def cb_draft_remind(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    try:
        minutes = int(callback.data.split(":")[2])
    except (ValueError, IndexError):
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    draft.remind_before = minutes
    await _save_draft(state, draft)
    await callback.answer("Готово")
    await render(callback, format_draft(draft), draft_kb())


# --- task actions ---------------------------------------------------------


@router.callback_query(F.data.startswith("task:card:"))
async def cb_task_card(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    try:
        task_id = int(parts[2])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    await callback.answer()
    await state.clear()
    await _show_card(callback, task_id, callback.from_user.id, view)


@router.callback_query(F.data.startswith("task:done:"))
async def cb_task_done(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    try:
        task_id = int(parts[2])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    try:
        await service.close_task(task_id, callback.from_user.id)
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("✅ Выполнено")
    await state.clear()
    await _show_view(callback, callback.from_user.id, view)


@router.callback_query(F.data.startswith("task:reopen:"))
async def cb_task_reopen(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    try:
        task_id = int(parts[2])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    try:
        await service.reopen_task(task_id, callback.from_user.id)
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Возвращено")
    await state.clear()
    await _show_view(callback, callback.from_user.id, view)


@router.callback_query(F.data.startswith("task:resched:"))
async def cb_task_resched(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) == 4:
        try:
            task_id = int(parts[2])
        except ValueError:
            return
        view = parts[3] if parts[3] in VIEWS else "today"
        task = await service.get_task(task_id, callback.from_user.id)
        await callback.answer()
        await state.clear()
        await render(
            callback,
            "📅 Когда?",
            reschedule_kb(task_id, view, task.is_event if task else False),
        )
        return
    if len(parts) != 5:
        return
    try:
        task_id = int(parts[2])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    option = parts[4]
    await _apply_reschedule(callback, state, task_id, view, option)


async def _apply_reschedule(
    callback: CallbackQuery,
    state: FSMContext,
    task_id: int,
    view: str,
    option: str,
) -> None:
    if option == "back":
        await callback.answer()
        await _show_card(callback, task_id, callback.from_user.id, view)
        return
    if option == "pick":
        await callback.answer()
        await state.set_state(TaskStates.pick_date)
        await state.update_data(task_id=task_id, view=view)
        await render(callback, "📅 Введи дату: сегодня, завтра, 20.12", None)
        return

    task = await service.get_task(task_id, callback.from_user.id)
    if task is None:
        await callback.answer("Задача не найдена", show_alert=True)
        return

    today = clock.today()
    if option == "today":
        new_date = today
    elif option == "tomorrow":
        new_date = today + timedelta(days=1)
    elif option == "day2":
        new_date = today + timedelta(days=2)
    elif option == "weekend":
        delta = (5 - today.weekday()) % 7
        new_date = today + timedelta(days=delta)
    elif option == "week":
        new_date = today + timedelta(days=7)
    elif option == "plus1":
        new_date = (task.due_date or today) + timedelta(days=1)
    elif option == "plus7":
        new_date = (task.due_date or today) + timedelta(days=7)
    elif option == "clear":
        if task.is_event:
            await callback.answer("У мероприятия должна быть дата", show_alert=True)
            return
        try:
            await service.unschedule_task(task_id, callback.from_user.id)
        except google_tasks.GoogleTasksError as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        await callback.answer("Дата убрана")
        await _show_view(callback, callback.from_user.id, view)
        return
    else:
        await callback.answer()
        return

    if task.due_date == new_date:
        await callback.answer("Уже на эту дату")
        await _show_card(callback, task_id, callback.from_user.id, view)
        return

    try:
        await service.move_task(task_id, callback.from_user.id, new_date)
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Перенесено")
    await _show_view(callback, callback.from_user.id, view)


@router.callback_query(F.data.startswith("task:edit:"))
async def cb_task_edit(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    try:
        task_id = int(parts[2])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    task = await service.get_task(task_id, callback.from_user.id)
    if task is None:
        await callback.answer("Задача не найдена", show_alert=True)
        return
    await callback.answer()
    await state.clear()
    await render(
        callback,
        "Что изменить?",
        edit_kb(task_id, view, task.is_event, task.due_time is not None),
    )


@router.callback_query(F.data.startswith("task:setkind:"))
async def cb_task_setkind(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 5:
        return
    target, task_id_text, view_text = parts[2], parts[3], parts[4]
    if target not in {KIND_TASK, KIND_EVENT}:
        return
    try:
        task_id = int(task_id_text)
    except ValueError:
        return
    view = view_text if view_text in VIEWS else "today"
    try:
        task = await service.edit_kind(task_id, callback.from_user.id, target)
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Готово")
    await state.clear()
    if task is None:
        await render(callback, "Задача не найдена.", back_to_tasks_kb(view))
        return
    await render(
        callback,
        format_task_card(task),
        task_card_kb(task.id, view, task.is_done, task.is_event),
    )


@router.callback_query(F.data.startswith("task:field:"))
async def cb_task_field(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 5:
        return
    field, task_id_text, view_text = parts[2], parts[3], parts[4]
    if field not in {
        "title",
        "date",
        "time",
        "end",
        "notes",
        "category",
        "reminder",
        "kind",
        "repeat",
    }:
        return
    try:
        task_id = int(task_id_text)
    except ValueError:
        return
    view = view_text if view_text in VIEWS else "today"
    task = await service.get_task(task_id, callback.from_user.id)
    if task is None:
        await callback.answer("Задача не найдена", show_alert=True)
        return
    if field == "repeat":
        if not task.is_event:
            await callback.answer("Повтор есть только у мероприятия", show_alert=True)
            return
        await callback.answer()
        await render(
            callback,
            "🔁 Как повторять?",
            recurrence_kb(task_id=task_id, view=view),
        )
        return
    if field == "kind":
        await callback.answer()
        await render(callback, "Тип записи:", kind_kb(task_id, view, task.is_event))
        return
    if field == "reminder":
        if task.due_time is None:
            await callback.answer("Сначала задай время", show_alert=True)
            return
        await callback.answer()
        await render(
            callback,
            "⏰ За сколько напомнить?",
            reminder_kb(task_id, view, task.is_event),
        )
        return
    await callback.answer()
    await state.set_state(TaskStates.edit_field)
    await state.update_data(
        mode="task",
        field=field,
        task_id=task_id,
        view=view,
    )
    prompt = (
        await _category_prompt(callback.from_user.id)
        if field == "category"
        else _edit_prompt(field, task.is_event, _current_for(field, task))
    )
    await render(callback, prompt, None)


@router.callback_query(F.data.startswith("task:repeat:"))
async def cb_task_repeat(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 5:
        return
    code = parts[2]
    try:
        task_id = int(parts[3])
    except ValueError:
        return
    view = parts[4] if parts[4] in VIEWS else "today"
    if code == "custom":
        await callback.answer()
        await state.set_state(TaskStates.edit_field)
        await state.update_data(
            mode="task",
            field="repeat",
            task_id=task_id,
            view=view,
        )
        await render(
            callback,
            "🔁 Через сколько дней повторять? Напиши число, например 4.",
            None,
        )
        return
    try:
        task = await service.edit_recurrence(
            task_id,
            callback.from_user.id,
            "" if code == "none" else code,
        )
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Готово")
    await state.clear()
    if task is None:
        await render(callback, "Мероприятие не найдено.", back_to_tasks_kb(view))
        return
    await render(
        callback,
        format_task_card(task),
        task_card_kb(task.id, view, task.is_done, task.is_event),
    )


@router.callback_query(F.data.startswith("task:remind:"))
async def cb_task_remind(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 5:
        return
    try:
        task_id = int(parts[2])
        minutes = int(parts[4])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    try:
        await service.edit_remind_before(task_id, callback.from_user.id, minutes)
    except Exception:
        log.exception("Ошибка изменения напоминания")
        await callback.answer("Не удалось изменить напоминание", show_alert=True)
        return
    await callback.answer("Готово")
    await _show_card(callback, task_id, callback.from_user.id, view)


@router.callback_query(F.data.startswith("task:del:"))
async def cb_task_del(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    try:
        task_id = int(parts[2])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    task = await service.get_task(task_id, callback.from_user.id)
    await callback.answer()
    prompt = "Удалить мероприятие?" if task is not None and task.is_event else "Удалить задачу?"
    await render(callback, prompt, confirm_delete_kb(task_id, view))


@router.callback_query(F.data.startswith("task:del_yes:"))
async def cb_task_del_yes(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    try:
        task_id = int(parts[2])
    except ValueError:
        return
    view = parts[3] if parts[3] in VIEWS else "today"
    try:
        deleted = await service.delete_task(task_id, callback.from_user.id)
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Удалено" if deleted else "Не найдено")
    await state.clear()
    await _show_view(callback, callback.from_user.id, view)


# --- batch actions --------------------------------------------------------


@router.callback_query(F.data.startswith("tasks:close_all:"))
async def cb_close_all(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    view = callback.data.split(":")[2]
    await callback.answer()
    await render(
        callback,
        "Закрыть все задачи на сегодня?",
        _confirm_batch_kb("close_all", view),
    )


@router.callback_query(F.data.startswith("tasks:close_all_yes:"))
async def cb_close_all_yes(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    view = callback.data.split(":")[2]
    try:
        tasks = await service.list_today(callback.from_user.id)
        count = 0
        for task in tasks:
            if not task.is_done and not task.is_event:
                await service.close_task(task.id, callback.from_user.id)
                count += 1
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer(f"Закрыто: {count}")
    await _show_view(callback, callback.from_user.id, view)


@router.callback_query(F.data.startswith("tasks:move_all:"))
async def cb_move_all(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    view = callback.data.split(":")[2]
    await callback.answer()
    await render(
        callback,
        "Перенести все задачи на завтра?",
        _confirm_batch_kb("move_all", view),
    )


@router.callback_query(F.data.startswith("tasks:move_all_yes:"))
async def cb_move_all_yes(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    view = callback.data.split(":")[2]
    try:
        tasks = await service.list_today(callback.from_user.id)
        count = 0
        for task in tasks:
            if not task.is_done and not task.is_event:
                await service.move_to_tomorrow(task.id, callback.from_user.id)
                count += 1
    except google_tasks.GoogleTasksError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer(f"Перенесено: {count}")
    await _show_view(callback, callback.from_user.id, view)


def _confirm_batch_kb(action: str, view: str):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Да",
                    callback_data=f"tasks:{action}_yes:{view}",
                ),
                InlineKeyboardButton(
                    text="Нет",
                    callback_data=f"tasks:{view}",
                ),
            ]
        ]
    )


# --- edit text ------------------------------------------------------------


@router.message(TaskStates.edit_field, F.voice)
async def handle_edit_voice(message: Message, state: FSMContext) -> None:
    if not await _allowed(message) or message.voice is None or message.bot is None:
        return
    data = await state.get_data()
    if data.get("mode") != "draft":
        await message.answer("После сохранения правка только текстом.")
        return
    field = data.get("field")
    if field not in {"title", "date", "time", "end", "notes", "category"}:
        return

    status = await message.answer("🎤 Распознаю…")
    try:
        buffer = BytesIO()
        await message.bot.download(message.voice, destination=buffer)
        raw = await ai.transcribe_audio(
            buffer.getvalue(),
            message.voice.mime_type or "audio/ogg",
        )
    except ai.AiError as exc:
        await status.edit_text(f"Не смог распознать: {_error(exc)}")
        return
    except Exception:
        log.exception("Ошибка голосовой правки поля")
        await status.edit_text("Не смог скачать голосовое.")
        return

    text = await _field_text_from_voice(field, raw)
    if not text:
        await status.edit_text("Не понял. Скажи ещё раз или напиши.")
        return

    draft = await _load_draft(state)
    if draft is None:
        await state.clear()
        await status.edit_text("Черновик потерялся, начни заново.")
        return

    updated = _update_draft(draft, field, text)
    if updated is None:
        await status.edit_text("Не понял. Скажи ещё раз или напиши.")
        return
    await _save_draft(state, updated)
    await status.edit_text(format_draft(updated), reply_markup=draft_kb())


async def _parse_by_ai(text: str) -> TaskDraft | None:
    try:
        return await ai.extract_from_text(text)
    except ai.AiError:
        return None


async def _field_text_from_voice(field: str, raw: str) -> str | None:
    text = (raw or "").strip()
    if not text:
        return None
    low = text.lower()

    if field in {"title", "notes", "category"}:
        return text

    if field == "date":
        if "без даты" in low:
            return "без даты"
        found = parse_date_text(text)
        if found is not None:
            return found.isoformat()
        parsed = await _parse_by_ai(text)
        return parsed.due_date.isoformat() if parsed and parsed.due_date else None

    if field == "time":
        if "без времени" in low or "убрать время" in low:
            return "-"
        time_range = parse_time_range(text)
        if time_range is not None:
            return f"{time_range[0]:%H:%M}–{time_range[1]:%H:%M}"
        found_time = parse_time_text(text)
        if found_time is not None:
            return found_time.strftime("%H:%M")
        parsed = await _parse_by_ai(text)
        if parsed and parsed.due_time:
            if parsed.is_event and parsed.end_time:
                return f"{parsed.due_time:%H:%M}–{parsed.end_time:%H:%M}"
            return parsed.due_time.strftime("%H:%M")
        return None

    if field == "end":
        found_date = parse_date_text(text)
        found_time = parse_time_text_without_date(text)
        if found_time is not None:
            if found_date is not None:
                return f"{found_date:%d.%m} {found_time:%H:%M}"
            return found_time.strftime("%H:%M")
        parsed = await _parse_by_ai(text)
        if parsed and parsed.end_time:
            if parsed.end_date and parsed.end_date != parsed.due_date:
                return f"{parsed.end_date:%d.%m} {parsed.end_time:%H:%M}"
            return parsed.end_time.strftime("%H:%M")
    return None


@router.message(TaskStates.edit_field, F.text, ~F.text.startswith("/"))
async def handle_edit_field(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    data = await state.get_data()
    mode = data.get("mode")
    field = data.get("field")
    text = (message.text or "").strip()
    if field not in {
        "title",
        "date",
        "time",
        "end",
        "notes",
        "category",
        "repeat",
    } or not text:
        return

    if mode == "draft":
        draft = _from_payload(data.get("draft") or {})
        updated = _update_draft(draft, field, text)
        if updated is None:
            await message.answer("Не понял. Попробуй ещё раз.")
            return
        await _save_draft(state, updated)
        await message.answer(format_draft(updated), reply_markup=draft_kb())
        return

    if mode != "task":
        await state.clear()
        return

    task_id = data.get("task_id")
    view = data.get("view") if data.get("view") in VIEWS else "today"
    if not isinstance(task_id, int):
        await state.clear()
        return
    task = await service.get_task(task_id, message.from_user.id)
    if task is None:
        await state.clear()
        await message.answer("Задача не найдена.")
        return

    try:
        if field == "title":
            title = text.strip()
            if not title:
                await message.answer("Название не может быть пустым.")
                return
            task = await service.edit_title(task_id, message.from_user.id, title)
        elif field == "notes":
            notes = "" if text == "-" else text
            task = await service.edit_notes(task_id, message.from_user.id, notes)
        elif field == "category":
            category = normalize_category("" if text == "-" else text)
            task = await service.edit_category(
                task_id, message.from_user.id, category
            )
        elif field == "repeat":
            if not task.is_event:
                await message.answer("Повтор есть только у мероприятия.")
                return
            days = _parse_repeat_days(text)
            if days is None:
                await message.answer("Не понял. Напиши число дней, например 4.")
                return
            task = await service.edit_recurrence(
                task_id,
                message.from_user.id,
                f"every:{days}" if days > 1 else "daily",
            )
        elif field == "end":
            if not task.is_event:
                await message.answer("Конец задаётся только у мероприятия.")
                return
            end_date = task.end_date or task.due_date
            end_time = task.end_time or task.due_time
            if text.lower() not in {"-", "без конца"}:
                end_date = parse_date_text(text) or end_date
                end_time = parse_time_text_without_date(text) or end_time
            if end_date is None:
                await message.answer("Не понял дату конца. Напиши, например, 12.12 18:00.")
                return
            task = await service.edit_end(
                task_id,
                message.from_user.id,
                end_date,
                end_time,
            )
        elif field == "date":
            ok, new_date = _parse_date_input(text)
            if not ok:
                await message.answer("Не понял дату. Напиши: сегодня, завтра, 20.12 или «без даты».")
                return
            if new_date is None:
                if task.is_event:
                    await message.answer("У мероприятия должна быть дата. Удалить можно кнопкой.")
                    return
                task = await service.unschedule_task(task_id, message.from_user.id)
            else:
                task = await service.edit_due(
                    task_id,
                    message.from_user.id,
                    new_date,
                    task.due_time,
                )
        else:
            if task.is_event:
                time_range = parse_time_range(text)
                if time_range is not None:
                    task = await service.edit_event_time(
                        task_id,
                        message.from_user.id,
                        time_range[0],
                        time_range[1],
                    )
                else:
                    new_time = parse_time_text(text)
                    if new_time is None:
                        await message.answer(
                            "Не понял время. Напиши 10:00–12:00, 10:00 или «без времени»."
                        )
                        return
                    task = await service.edit_due(
                        task_id,
                        message.from_user.id,
                        task.due_date,
                        new_time,
                    )
            else:
                if text.lower() in {"нет", "-", "без времени"}:
                    new_time = None
                else:
                    new_time = parse_time_text(text)
                    if new_time is None:
                        await message.answer("Не понял время. Напиши 15:00 или «без времени».")
                        return
                task = await service.edit_due(
                    task_id,
                    message.from_user.id,
                    task.due_date,
                    new_time,
                )
    except ValueError as exc:
        await message.answer(_error(exc))
        return
    except google_tasks.GoogleTasksError as exc:
        await message.answer(f"Не смог обновить Google: {_error(exc)}")
        return

    await state.clear()
    if task is None:
        await message.answer("Задача не найдена.")
        return
    await message.answer(
        format_task_card(task),
        reply_markup=task_card_kb(task.id, view, task.is_done, task.is_event),
    )


@router.message(TaskStates.pick_date, F.text, ~F.text.startswith("/"))
async def handle_pick_date(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    text = (message.text or "").strip()
    ok, new_date = _parse_date_input(text)
    if not ok or new_date is None:
        await message.answer("Не понял дату. Напиши: сегодня, завтра, 20.12.")
        return
    data = await state.get_data()
    task_id = data.get("task_id")
    view = data.get("view") if data.get("view") in VIEWS else "today"
    if not isinstance(task_id, int):
        await state.clear()
        return
    try:
        await service.move_task(task_id, message.from_user.id, new_date)
    except google_tasks.GoogleTasksError as exc:
        await message.answer(f"Не смог перенести: {_error(exc)}")
        return
    await state.clear()
    await message.answer("📅 Перенесено.")
    await _show_view(message, message.from_user.id, view)


def _update_draft(draft: TaskDraft, field: str, text: str) -> TaskDraft | None:
    if field == "title":
        title = text.strip()
        if not title:
            return None
        draft.title = title
    elif field == "notes":
        draft.notes = "" if text == "-" else text
    elif field == "category":
        draft.category = normalize_category("" if text == "-" else text)
    elif field == "date":
        ok, new_date = _parse_date_input(text)
        if not ok:
            return None
        draft.due_date = new_date
        if new_date is None:
            draft.due_time = None
            if not draft.is_event:
                draft.remind_before = 0
        if draft.is_event:
            if new_date is None:
                _as_task(draft)
            elif draft.end_date is None or draft.end_date < new_date:
                start = datetime.combine(new_date, draft.due_time or time(9, 0))
                end = start + timedelta(hours=1)
                draft.end_date = end.date()
                draft.end_time = end.time()
    elif field == "time":
        had_time = draft.due_time is not None
        if draft.is_event:
            time_range = parse_time_range(text)
            if time_range is not None:
                start_time, end_time = time_range
                if end_time <= start_time:
                    return None
                draft.due_time = start_time
                draft.end_time = end_time
                draft.end_date = draft.due_date
                return draft
        if text.lower() in {"нет", "-", "без времени"}:
            if draft.is_event:
                return None
            draft.due_time = None
            draft.remind_before = 0
        else:
            new_time = parse_time_text(text)
            if new_time is None:
                return None
            if draft.is_event:
                duration = _draft_duration(draft)
                start = datetime.combine(
                    draft.due_date or clock.today(), new_time
                )
                end = start + duration
                draft.due_time = new_time
                draft.end_date = end.date()
                draft.end_time = end.time()
            else:
                draft.due_time = new_time
                if not had_time and draft.remind_before == 0:
                    draft.remind_before = 10
    elif field == "repeat":
        if not draft.is_event:
            return None
        days = _parse_repeat_days(text)
        if days is None:
            return None
        draft.recurrence = f"every:{days}" if days > 1 else "daily"
    elif field == "end":
        if not draft.is_event:
            return None
        end_date = draft.end_date or draft.due_date
        end_time = draft.end_time or draft.due_time
        if text.lower() not in {"-", "без конца"}:
            end_date = parse_date_text(text) or end_date
            end_time = parse_time_text_without_date(text) or end_time
        if end_date is None:
            return None
        start = datetime.combine(
            draft.due_date or clock.today(),
            draft.due_time or time(9, 0),
        )
        end = datetime.combine(end_date, end_time or time(9, 0))
        if end <= start:
            return None
        draft.end_date = end.date()
        draft.end_time = end.time()
    return draft


def _draft_duration(draft: TaskDraft) -> timedelta:
    if draft.due_date is None or draft.due_time is None:
        return timedelta(hours=1)
    start = datetime.combine(draft.due_date, draft.due_time)
    end = datetime.combine(
        draft.end_date or draft.due_date,
        draft.end_time or draft.due_time,
    )
    if end <= start:
        return timedelta(hours=1)
    return end - start


def _parse_date_input(value: str) -> tuple[bool, date | None]:
    text = value.strip()
    if text.lower() in {"без даты", "нет", "-", ""}:
        return True, None
    parsed = parse_date_text(text)
    return (parsed is not None), parsed


def _parse_repeat_days(value: str) -> int | None:
    match = re.search(r"\d{1,3}", value or "")
    if not match:
        return None
    days = int(match.group(0))
    if not 1 <= days <= 365:
        return None
    return days


def _current_for(field: str, item) -> str:
    if field == "repeat":
        return recurrence_label(getattr(item, "recurrence", ""))
    if field == "time":
        if item.due_time is None:
            return "не задано"
        if getattr(item, "is_event", False) and item.end_time:
            return f"{item.due_time:%H:%M}–{item.end_time:%H:%M}"
        return f"{item.due_time:%H:%M}"
    if field == "end":
        return f"{item.end_time:%H:%M}" if item.end_time else "не задано"
    return ""


def _edit_prompt(field: str, is_event: bool = False, current: str = "") -> str:
    if field == "title":
        return "✏️ Введи новое название: текстом или голосом."
    if field == "category":
        return "🏷 Введи категорию: текстом или голосом, или «-», чтобы убрать"
    if field == "date":
        return "📅 Введи дату текстом или голосом: сегодня, завтра, 20.12."
    if field == "time":
        if is_event:
            return (
                f"🕒 Сейчас {current}. Скажи или напиши начало (14:00) "
                "или интервал (14:00–16:00)."
            )
        return "🕒 Введи время текстом или голосом: 15:00 или «без времени»"
    if field == "end":
        return (
            f"🏁 Сейчас конец {current}. Скажи или напиши новый: "
            "18:00 или 12.12 18:00."
        )
    if field == "repeat":
        return (
            f"🔁 Сейчас повтор: {current}. Через сколько дней повторять? "
            "Напиши число, например 4."
        )
    return "📝 Введи заметки текстом или голосом; «-» очищает."


async def _category_prompt(user_id: int) -> str:
    try:
        categories = await service.categories(user_id)
    except Exception:
        categories = []
    base = "🏷 Введи категорию"
    if categories:
        base += ": " + ", ".join(categories[:8])
    return base + ". Или «-», чтобы убрать."
