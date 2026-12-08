from __future__ import annotations

import re

from app.core.commands import collect_commands
from app.modules import transport

_COMMAND_RE = re.compile(r"^[a-z0-9_]{1,32}$")


def test_collect_commands_has_core_and_transport() -> None:
    commands = collect_commands((transport.module,))
    names = [command.command for command in commands]

    assert names[0] == "start"
    assert names[-1] == "help"
    assert {
        "menu",
        "transport",
        "search",
        "bus",
        "train",
        "watches",
        "stop",
    } <= set(names)
    assert len(names) == len(set(names))


def test_command_names_and_descriptions_are_valid() -> None:
    commands = collect_commands((transport.module,))
    for command in commands:
        assert _COMMAND_RE.match(command.command), command.command
        assert 3 <= len(command.description) <= 256
