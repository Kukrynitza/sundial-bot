from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Awaitable, Callable

from aiogram import Bot, Router

if TYPE_CHECKING:
    from .commands import CommandInfo
    from .scheduler import Scheduler


@dataclass(frozen=True)
class MenuItem:
    """Пункт главного меню. Пункты с одинаковым row стоят в одной строке."""

    label: str
    callback: str
    row: int = 0


@dataclass(frozen=True)
class Module:
    """Контракт модуля: роутер, пункты меню, справка и фоновые задачи."""

    name: str
    router: Router
    menus: tuple[MenuItem, ...] = ()
    commands: tuple[CommandInfo, ...] = ()
    help_text: str = ""
    setup: Callable[[Bot, "Scheduler"], Awaitable[None]] | None = None
    extra: dict = field(default_factory=dict)
