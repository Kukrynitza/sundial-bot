from __future__ import annotations

import time

import pytest

from app.modules.transport.adapters import pass_rw
from app.modules.transport.adapters.base import SourceUnavailable


@pytest.mark.asyncio
async def test_global_cooldown_blocks_requests(monkeypatch) -> None:
    monkeypatch.setattr(pass_rw, "_DIRECT_DISABLED_UNTIL", time.monotonic() + 60)
    adapter = pass_rw.PassRwAdapter()
    try:
        with pytest.raises(SourceUnavailable):
            await adapter._request("GET", "/ru/")
    finally:
        await adapter.aclose()
