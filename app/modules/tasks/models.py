from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time

KIND_TASK = "task"
KIND_EVENT = "event"
REMOTE_TASKS = "tasks"
REMOTE_CALENDAR = "calendar"


@dataclass(slots=True)
class TaskDraft:
    title: str
    due_date: date | None = None
    due_time: time | None = None
    notes: str = ""
    remind_before: int = 10
    kind: str = KIND_TASK
    category: str = ""
    end_date: date | None = None
    end_time: time | None = None
    recurrence: str = ""

    @property
    def is_event(self) -> bool:
        return self.kind == KIND_EVENT


@dataclass(slots=True)
class Task:
    id: int
    user_id: int
    remote_id: str
    title: str
    notes: str
    due_date: date | None
    due_time: time | None
    remind_before: int
    reminded_at: float | None
    status: str
    kind: str = KIND_TASK
    category: str = ""
    end_date: date | None = None
    end_time: time | None = None
    remote_kind: str = REMOTE_TASKS
    recurrence: str = ""
    repeat_days: int = 0
    created_at: float | None = None
    updated_at: float | None = None

    @property
    def is_done(self) -> bool:
        return self.status == "done"

    @property
    def is_inbox(self) -> bool:
        return self.due_date is None

    @property
    def is_event(self) -> bool:
        return self.kind == KIND_EVENT
