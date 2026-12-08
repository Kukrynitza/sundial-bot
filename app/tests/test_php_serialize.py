from __future__ import annotations

from app.modules.transport.php_serialize import as_list, loads


def test_simple_array() -> None:
    payload = 'a:2:{s:1:"a";i:1;s:1:"b";s:3:"abc";}'
    assert loads(payload) == {"a": 1, "b": "abc"}


def test_utf8_string_length_in_bytes() -> None:
    text = "Минск"
    payload = f'a:1:{{s:4:"name";s:{len(text.encode("utf-8"))}:"{text}";}}'
    assert loads(payload)["name"] == text


def test_nested_list() -> None:
    payload = 'a:2:{i:0;s:3:"one";i:1;s:3:"two";}'
    value = loads(payload)
    assert as_list(value) == ["one", "two"]
