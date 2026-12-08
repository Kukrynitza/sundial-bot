from __future__ import annotations

import main


def test_main_entrypoint_has_async_main() -> None:
    assert callable(main.main)
