"""Минимальный декодер PHP serialize().

pass.rw.by кладёт данные поезда в скрытое поле `input.js-sch-item-route`
в виде PHP-сериализованного массива. Длина строк в PHP считается в байтах,
поэтому декодируем UTF-8 байты, а не str.

Идея и структура вдохновлены MIT-проектом Exist-Ed/passrw-alerts.
"""

from __future__ import annotations

from typing import Any


class PhpUnserializeError(ValueError):
    pass


def loads(data: str | bytes) -> Any:
    raw = data.encode() if isinstance(data, str) else data
    value, end = _decode(raw, 0)
    if end != len(raw):
        raise PhpUnserializeError(f"лишние данные на байте {end}")
    return value


def _decode(raw: bytes, pos: int) -> tuple[Any, int]:
    kind = raw[pos : pos + 1]
    try:
        if kind == b"N":
            return None, pos + 2

        if kind in {b"b", b"i", b"d"}:
            end = raw.index(b";", pos)
            token = raw[pos + 2 : end].decode()
            if kind == b"b":
                return token == "1", end + 1
            if kind == b"i":
                return int(token), end + 1
            return float(token), end + 1

        if kind == b"s":
            colon = raw.index(b":", pos + 2)
            length = int(raw[pos + 2 : colon])
            start = colon + 2
            return raw[start : start + length].decode(), start + length + 2

        if kind == b"a":
            colon = raw.index(b":", pos + 2)
            count = int(raw[pos + 2 : colon])
            pos = colon + 2
            result: dict[Any, Any] = {}
            for _ in range(count):
                key, pos = _decode(raw, pos)
                result[key], pos = _decode(raw, pos)
            return result, pos + 1
    except (ValueError, IndexError) as error:
        raise PhpUnserializeError(f"ошибка на байте {pos}") from error

    raise PhpUnserializeError(f"неизвестный тип {kind!r} на байте {pos}")


def as_list(value: dict[int, Any] | None) -> list[Any]:
    """PHP-список приходит как {0: ..., 1: ...}; возвращаем значения по порядку."""
    if not value:
        return []
    try:
        return [value[key] for key in sorted(value)]
    except TypeError:
        return list(value.values())
