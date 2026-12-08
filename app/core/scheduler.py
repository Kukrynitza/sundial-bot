from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

log = logging.getLogger(__name__)


@dataclass
class ScheduledJob:
    name: str
    interval: float
    func: Callable[[], Awaitable[None]]
    last_run: float = 0.0


class Scheduler:
    """Один цикл на всё приложение. Модули регистрируют свои задачи."""

    def __init__(self) -> None:
        self._jobs: list[ScheduledJob] = []

    def every(
        self,
        name: str,
        interval: float,
        func: Callable[[], Awaitable[None]],
    ) -> None:
        self._jobs.append(ScheduledJob(name=name, interval=interval, func=func))

    async def run(self) -> None:
        log.info("Планировщик запущен: %s задач", len(self._jobs))
        while True:
            now = time.monotonic()
            for job in self._jobs:
                if now - job.last_run < job.interval:
                    continue
                job.last_run = now
                try:
                    await job.func()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("Ошибка в задаче %s", job.name)
            await asyncio.sleep(1)
