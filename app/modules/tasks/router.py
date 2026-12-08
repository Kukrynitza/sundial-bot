from __future__ import annotations

import logging
from datetime import date, time
from io import BytesIO

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.core import clock
from app.core.owner import is_owner
from app.core.ui import main_menu_reply_kb, render

from . import ai, calendar, service, storage
from .formatting import (
    format_day_title,
    format_draft,
    format_task_card,
    format_task_list,
)
from .keyboards import (
    back_to_tasks_kb,
    confirm_delete_kb,
    draft_edit_kb,
    draft_kb,
    task_card_kb,
    task_edit_kb,
    task_list_kb,
    tasks_menu_kb,
)
from .models import TaskDraft
from .parsing import parse_date_text, parse_time_text

log = logging.getLogger(__name__)
router = Router(name="tasks")

MENU_TEXT = "✅ Задачи"


class TaskStates(StatesGroup):
    waiting_text = State()
    edit_field = State()


def _payload(draft: TaskDraft) -> dict:
    return {
        "title": draft.title,
        "date": draft.due_date.isoformat() if draft.due_date else None,
        "time": draft.due_time.strftime("%H:%M") if draft.due_time else None,
        "notes": draft.notes,
    }


def _from_payload(data: dict) -> TaskDraft:
    due_date = None
    if data.get("date"):
        try:
            due_date = date.fromisoformat(str(data["date"]))
        except ValueError:
            due_date = None
    due_time = None
    if data.get("time"):
        try:
            due_time = time.fromisoformat(str(data["time"]))
        except ValueError:
            due_time = None
    return TaskDraft(
        title=str(data.get("title") or "Задача"),
        due_date=due_date,
        due_time=due_time,
        notes=str(data.get("notes") or ""),
    )


async def _allowed(event: Message | CallbackQuery) -> bool:
    return await is_owner(event.from_user.id)


async def _save_draft(state: FSMContext, draft: TaskDraft) -> None:
    await state.set_state(None)
    await state.update_data(draft=_payload(draft))


async def _load_draft(state: FSMContext) -> TaskDraft | None:
    data = await state.get_data()
    payload = data.get("draft")
    if not isinstance(payload, dict):
        return None
    return _from_payload(payload)


async def _show_tasks_menu(event: Message | CallbackQuery) -> None:
    await render(
        event,
        "✅ <b>Задачи</b>\n\n"
        "Голосом или текстом добавь задачу, а потом закрывай её кнопками.",
        tasks_menu_kb(),
    )


async def _show_list(
    event: Message | CallbackQuery,
    user_id: int,
    *,
    mode: str,
) -> None:
    if mode == "week":
        tasks = await service.list_week(user_id)
        title = "Задачи на неделю"
        empty = "На неделю задач нет."
    else:
        tasks = await service.list_day(user_id)
        title = format_day_title(clock.today())
        empty = "На сегодня задач нет."

    await render(
        event,
        format_task_list(tasks, title=title, empty=empty),
        task_list_kb(tasks),
    )


async def _show_task_card(event: Message | CallbackQuery, task_id: int, user_id: int) -> None:
    task = await service.get_task(task_id, user_id)
    if task is None:
        await render(event, "Задача не найдена.", back_to_tasks_kb())
        return
    await render(event, format_task_card(task), task_card_kb(task.id))


@router.message(Command("tasks"))
async def cmd_tasks(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_tasks_menu(message)


@router.message(Command("tasks_add"))
async def cmd_tasks_add(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await state.set_state(TaskStates.waiting_text)
    await message.answer(
        "➕ <b>Новая задача</b>\n\n"
        "Напиши текстом или отправь голосовое, например:\n"
        "<code>завтра в 15:00 созвон с врачом</code>",
        reply_markup=main_menu_reply_kb(),
    )


@router.message(Command("tasks_today"))
async def cmd_tasks_today(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_list(message, message.from_user.id, mode="today")


@router.message(Command("tasks_week"))
async def cmd_tasks_week(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_list(message, message.from_user.id, mode="week")


@router.message(F.text == MENU_TEXT)
async def reply_tasks(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    await state.clear()
    await _show_tasks_menu(message)


@router.callback_query(F.data == "menu:tasks")
async def cb_menu_tasks(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await _show_tasks_menu(callback)


@router.callback_query(F.data == "tasks:main")
async def cb_tasks_main(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await _show_tasks_menu(callback)


@router.callback_query(F.data == "tasks:add")
async def cb_tasks_add(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await state.set_state(TaskStates.waiting_text)
    await render(
        callback,
        "➕ <b>Новая задача</b>\n\n"
        "Напиши текстом или отправь голосовое, например:\n"
        "<code>завтра в 15:00 созвон с врачом</code>",
        None,
    )


@router.callback_query(F.data == "tasks:today")
async def cb_tasks_today(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await _show_list(callback, callback.from_user.id, mode="today")


@router.callback_query(F.data == "tasks:week")
async def cb_tasks_week(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    await callback.answer()
    await state.clear()
    await _show_list(callback, callback.from_user.id, mode="week")


# --- voice and text input -------------------------------------------------


@router.message(F.voice)
async def handle_voice(message: Message, state: FSMContext) -> None:
    if not await _allowed(message) or message.voice is None or message.bot is None:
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
            f"Не смог распознать: {exc}\n\nНапиши задачу текстом или попробуй ещё раз."
        )
        return
    except Exception:
        log.exception("Ошибка голосового распознавания")
        await status.edit_text("Не смог скачать голосовое. Напиши задачу текстом.")
        return

    await _save_draft(state, draft)
    await status.edit_text(format_draft(draft), reply_markup=draft_kb())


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
        draft = TaskDraft(title=text, due_date=clock.today(), notes="")
        await _save_draft(state, draft)
        await status.edit_text(
            format_draft(draft) + f"\n\n⚠️ {exc}",
            reply_markup=draft_kb(),
        )
        return

    await _save_draft(state, draft)
    await status.edit_text(format_draft(draft), reply_markup=draft_kb())


# --- draft callbacks -------------------------------------------------------


@router.callback_query(F.data == "draft:save")
async def cb_draft_save(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    draft = await _load_draft(state)
    if draft is None:
        await callback.answer("Черновик потерялся, начни заново", show_alert=True)
        return
    await callback.answer()
    try:
        task = await service.create_from_draft(callback.from_user.id, draft)
    except calendar.CalendarError as exc:
        await render(callback, f"Не смог сохранить в календарь: {exc}", draft_kb())
        return
    except Exception:
        log.exception("Ошибка сохранения задачи")
        await render(callback, "Не смог сохранить задачу. Попробуй ещё раз.", draft_kb())
        return

    await state.clear()
    await render(callback, format_task_card(task), task_card_kb(task.id))


@router.callback_query(F.data == "draft:edit")
async def cb_draft_edit(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    if await _load_draft(state) is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    await callback.answer()
    await render(callback, "Что изменить?", draft_edit_kb())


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
    await render(callback, "Отменено.", back_to_tasks_kb())


@router.callback_query(F.data.startswith("draft:field:"))
async def cb_draft_field(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    field = callback.data.split(":")[2]
    if field not in {"title", "date", "time", "notes"}:
        return
    if await _load_draft(state) is None:
        await callback.answer("Черновик потерялся", show_alert=True)
        return
    await callback.answer()
    await state.set_state(TaskStates.edit_field)
    await state.update_data(mode="draft", field=field)
    await render(callback, _edit_prompt(field, draft=True), None)


# --- task callbacks --------------------------------------------------------


@router.callback_query(F.data.startswith("task:card:"))
async def cb_task_card(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    task_id = _int_tail(callback.data)
    if task_id is None:
        return
    await callback.answer()
    await state.clear()
    await _show_task_card(callback, task_id, callback.from_user.id)


@router.callback_query(F.data.startswith("task:done:"))
async def cb_task_done(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    task_id = _int_tail(callback.data)
    if task_id is None:
        return
    try:
        task = await service.close_task(task_id, callback.from_user.id)
    except calendar.CalendarError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Готово")
    if task is None:
        await render(callback, "Задача не найдена.", back_to_tasks_kb())
        return
    await state.clear()
    await render(callback, format_task_card(task), task_card_kb(task.id))


@router.callback_query(F.data.startswith("task:edit:"))
async def cb_task_edit(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    task_id = _int_tail(callback.data)
    if task_id is None:
        return
    task = await service.get_task(task_id, callback.from_user.id)
    if task is None:
        await callback.answer("Задача не найдена", show_alert=True)
        return
    await callback.answer()
    await state.clear()
    await render(callback, "Что изменить?", task_edit_kb(task.id))


@router.callback_query(F.data.startswith("task:field:"))
async def cb_task_field(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    parts = callback.data.split(":")
    if len(parts) != 4:
        return
    field, task_id_text = parts[2], parts[3]
    if field not in {"title", "date", "time", "notes"}:
        return
    try:
        task_id = int(task_id_text)
    except ValueError:
        return
    task = await service.get_task(task_id, callback.from_user.id)
    if task is None:
        await callback.answer("Задача не найдена", show_alert=True)
        return
    await callback.answer()
    await state.set_state(TaskStates.edit_field)
    await state.update_data(mode="task", field=field, task_id=task_id)
    await render(callback, _edit_prompt(field, draft=False), None)


@router.callback_query(F.data.startswith("task:move:"))
async def cb_task_move(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    task_id = _int_tail(callback.data)
    if task_id is None:
        return
    try:
        task = await service.move_to_tomorrow(task_id, callback.from_user.id)
    except calendar.CalendarError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Перенесено")
    if task is None:
        await render(callback, "Задача не найдена.", back_to_tasks_kb())
        return
    await state.clear()
    await render(
        callback,
        format_task_card(task) + "\n\n➡️ Перенесено на завтра.",
        task_card_kb(task.id),
    )


@router.callback_query(F.data.startswith("task:del:"))
async def cb_task_del(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    task_id = _int_tail(callback.data)
    if task_id is None:
        return
    await callback.answer()
    await render(callback, "Удалить задачу?", confirm_delete_kb(task_id))


@router.callback_query(F.data.startswith("task:del_yes:"))
async def cb_task_del_yes(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _allowed(callback):
        return
    task_id = _int_tail(callback.data)
    if task_id is None:
        return
    try:
        deleted = await service.delete_task(task_id, callback.from_user.id)
    except calendar.CalendarError as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    await callback.answer("Удалено")
    await state.clear()
    if deleted:
        await render(callback, "🗑 Задача удалена.", back_to_tasks_kb())
    else:
        await render(callback, "Задача не найдена.", back_to_tasks_kb())


# --- edit field text -------------------------------------------------------


@router.message(TaskStates.edit_field, F.text, ~F.text.startswith("/"))
async def handle_edit_field(message: Message, state: FSMContext) -> None:
    if not await _allowed(message):
        return
    data = await state.get_data()
    mode = data.get("mode")
    field = data.get("field")
    text = (message.text or "").strip()
    if field not in {"title", "date", "time", "notes"} or not text:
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

    if mode == "task":
        task_id = data.get("task_id")
        if not isinstance(task_id, int):
            await state.clear()
            return
        try:
            if field == "title":
                task = await service.edit_title(task_id, message.from_user.id, text)
            elif field == "notes":
                notes = "" if text == "-" else text
                task = await service.edit_notes(task_id, message.from_user.id, notes)
            elif field == "date":
                new_date = parse_date_text(text)
                if new_date is None:
                    await message.answer("Не понял дату. Напиши: сегодня, завтра, 20.12.")
                    return
                task = await service.get_task(task_id, message.from_user.id)
                if task is None:
                    await message.answer("Задача не найдена.")
                    return
                task = await service.edit_due(
                    task_id,
                    message.from_user.id,
                    new_date,
                    task.due_time,
                )
            else:
                new_time = None if text.lower() in {"нет", "-", "без времени"} else parse_time_text(text)
                if new_time is None and text.lower() not in {"нет", "-", "без времени"}:
                    await message.answer("Не понял время. Напиши: 15:00 или «без времени».")
                    return
                task = await service.get_task(task_id, message.from_user.id)
                if task is None:
                    await message.answer("Задача не найдена.")
                    return
                task = await service.edit_due(
                    task_id,
                    message.from_user.id,
                    task.due_date,
                    new_time,
                )
        except calendar.CalendarError as exc:
            await message.answer(f"Не смог обновить календарь: {exc}")
            return

        await state.clear()
        if task is None:
            await message.answer("Задача не найдена.")
            return
        await message.answer(format_task_card(task), reply_markup=task_card_kb(task.id))


def _update_draft(draft: TaskDraft, field: str, text: str) -> TaskDraft | None:
    if field == "title":
        title = text.strip()
        if not title:
            return None
        draft.title = title
    elif field == "notes":
        draft.notes = "" if text == "-" else text
    elif field == "date":
        new_date = parse_date_text(text)
        if new_date is None:
            return None
        draft.due_date = new_date
    elif field == "time":
        if text.lower() in {"нет", "-", "без времени"}:
            draft.due_time = None
        else:
            new_time = parse_time_text(text)
            if new_time is None:
                return None
            draft.due_time = new_time
    return draft


def _edit_prompt(field: str, *, draft: bool) -> str:
    prefix = "Новое значение" if draft else "Новое значение"
    if field == "title":
        return f"✏️ {prefix} названия:"
    if field == "date":
        return f"📅 {prefix} даты: сегодня, завтра, 20.12"
    if field == "time":
        return f"🕒 {prefix} времени: 15:00 или «без времени»"
    return f"📝 {prefix} дополнений: текст или «-», чтобы очистить"


def _int_tail(data: str) -> int | None:
    try:
        return int(data.rsplit(":", 1)[1])
    except (ValueError, IndexError):
        return None
