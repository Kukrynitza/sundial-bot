from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time


@dataclass(slots=True)
class TaskDraft:
    title: str
    due_date: date | None = None
    due_time: time | None = None
    notes: str = ""


@dataclass(slots=True)
class Task:
    id: int
    user_id: int
    event_id: str
    title: str
    notes: str
    due_date: date
    due_time: time | None
    status: str
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def is_done(self) -> bool:
        return self.status == "done"
