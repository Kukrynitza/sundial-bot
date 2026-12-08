from __future__ import annotations

from dataclasses import dataclass

from aiogram.types import BotCommand


@dataclass(frozen=True)
class CommandInfo:
    """Команда для подсказок Telegram (меню «/»)."""

    name: str
    description: str
    order: int = 100

    def to_bot_command(self) -> BotCommand:
        return BotCommand(command=self.name, description=self.description)


CORE_COMMANDS: tuple[CommandInfo, ...] = (
    CommandInfo("start", "Запустить бота и открыть меню", order=0),
    CommandInfo("menu", "Главное меню", order=10),
    CommandInfo("chatid", "ID чата для GROUP_CHAT_ID", order=5),
)


def collect_commands(modules) -> list[BotCommand]:
    """Собирает команды ядра и модулей без дублей, по порядку."""
    seen: set[str] = set()
    items: list[CommandInfo] = []
    for command in CORE_COMMANDS:
        if command.name not in seen:
            seen.add(command.name)
            items.append(command)
    for module in modules:
        for command in module.commands:
            if command.name not in seen:
                seen.add(command.name)
                items.append(command)
    items.sort(key=lambda item: (item.order, item.name))
    return [item.to_bot_command() for item in items]
