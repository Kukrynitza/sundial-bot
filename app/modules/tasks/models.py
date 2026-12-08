from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time


@dataclass(slots=True)
class TaskDraft:
    title: str
    due_date: date | None = None
    due_time: time | None = None
    notes: str = ""
    remind_before: int = 10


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
    created_at: float | None = None
    updated_at: float | None = None

    @property
    def is_done(self) -> bool:
        return self.status == "done"

    @property
    def is_inbox(self) -> bool:
        return self.due_date is None
