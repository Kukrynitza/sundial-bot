from __future__ import annotations

import re

from app.core.commands import collect_commands
from app.modules import movies, tasks, transport

_COMMAND_RE = re.compile(r"^[a-z0-9_]{1,32}$")


def test_collect_commands_has_core_transport_and_tasks() -> None:
    commands = collect_commands((tasks.module, movies.module, transport.module))
    names = [command.command for command in commands]

    assert names[0] == "start"
    assert names[-1] == "movies_export"
    assert {
        "menu",
        "transport",
        "transport_search",
        "transport_bus",
        "transport_train",
        "transport_watches",
        "transport_stop",
        "tasks",
        "tasks_add",
        "tasks_today",
        "tasks_week",
        "tasks_inbox",
        "hosting",
        "movies",
        "movies_rated",
        "movies_watchlist",
        "movies_export",
    } <= set(names)
    assert "help" not in names
    assert "stop" not in names
    assert len(names) == len(set(names))


def test_command_names_and_descriptions_are_valid() -> None:
    commands = collect_commands((tasks.module, movies.module, transport.module))
    for command in commands:
        assert _COMMAND_RE.match(command.command), command.command
        assert 3 <= len(command.description) <= 256
