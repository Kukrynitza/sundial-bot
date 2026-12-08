from __future__ import annotations

import asyncio

import pytest

from app.core import db
from app.modules.transport import storage
from app.tests.helpers import make_trip


@pytest.mark.asyncio
async def test_search_meta_and_recent_routes(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    trip = make_trip(0)
    await storage.save_search(
        "tok",
        [trip],
        {"from_city": "Минск", "to_city": "Гомель", "transport": "all"},
    )

    trips = await storage.get_search("tok")
    assert trips is not None
    assert len(trips) == 1
    assert trips[0].trip_key == "k0"

    meta = await storage.get_search_meta("tok")
    assert meta["from_city"] == "Минск"
    assert meta["transport"] == "all"

    for index in range(6):
        await storage.save_recent_route(1, f"Город{index}", "Куда", "all")
        await asyncio.sleep(0.01)

    recents = await storage.get_recent_routes(1)
    assert len(recents) == 5
    assert recents[0]["from_city"] == "Город5"

    route = await storage.get_recent_route(int(recents[0]["id"]), 1)
    assert route is not None
    assert route["from_city"] == "Город5"


@pytest.mark.asyncio
async def test_stop_all_watches(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    first = await storage.add_watch(1, make_trip(0), "2026-12-08")
    second = await storage.add_watch(1, make_trip(1), "2026-12-08")

    assert await storage.is_watch_active(first)
    assert await storage.is_watch_active(second)

    stopped = await storage.deactivate_all_watches(1)
    assert stopped == 2
    assert not await storage.is_watch_active(first)
    assert not await storage.is_watch_active(second)
    assert await storage.list_watches(1) == []
