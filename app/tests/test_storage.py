from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.core import db
from app.modules.transport import storage
from app.modules.transport.models import SeatOption, Trip


def sample_trip() -> Trip:
    departure = datetime(2026, 12, 8, 9, 28)
    arrival = departure + timedelta(hours=5)
    return Trip(
        source="atlasbus",
        transport="bus",
        from_city="Минск",
        to_city="Витебск",
        departure=departure,
        arrival=arrival,
        duration=arrival - departure,
        carrier="ООО Тест",
        options=[
            SeatOption(
                label="Автобус",
                seats=0,
                price=Decimal("35"),
                currency="BYN",
            )
        ],
        buy_url="https://example.com",
        trip_key="trip-1",
        trip_number="500",
    )


@pytest.mark.asyncio
async def test_storage_lifecycle(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await db.init_core()
    await storage.init_db()

    await db.set_owner(777)
    assert await db.get_owner() == 777

    await db.set_kv("hello", "world")
    assert await db.get_kv("hello") == "world"

    trip = sample_trip()
    watch_id = await storage.add_watch(777, trip, "2026-12-08")
    assert watch_id > 0

    watches = await storage.list_watches(777)
    assert len(watches) == 1
    assert watches[0]["trip_key"] == "trip-1"

    # Повторное добавление не создаёт дубль.
    assert await storage.add_watch(777, trip, "2026-12-08") == watch_id
    assert len(await storage.list_watches(777)) == 1

    await storage.pause_watch(watch_id, 0)
    assert await storage.list_watches(777) == []

    await storage.resume_watch(watch_id)
    assert len(await storage.list_watches(777)) == 1

    await storage.deactivate_watch(watch_id, 777)
    assert await storage.list_watches(777) == []


@pytest.mark.asyncio
async def test_search_snapshot(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "bot.db")
    await storage.init_db()

    trip = sample_trip()
    await storage.save_search("token-1", [trip])

    restored = await storage.get_search("token-1")
    assert restored is not None
    assert len(restored) == 1
    assert restored[0].trip_key == "trip-1"
    assert restored[0].from_city == "Минск"
