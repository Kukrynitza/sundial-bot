from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite

from .models import Trip
from .serialization import trip_label, trip_to_dict

DB_PATH = Path("data/bot.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS searches (
    token TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    trip_key TEXT NOT NULL,
    from_city TEXT NOT NULL,
    to_city TEXT NOT NULL,
    on_date TEXT NOT NULL,
    departure TEXT NOT NULL,
    label TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    last_seats INTEGER,
    last_checked REAL,
    created_at REAL NOT NULL,
    notified_at REAL
);

CREATE INDEX IF NOT EXISTS idx_watches_active ON watches(active, source, on_date);

CREATE TABLE IF NOT EXISTS recent_routes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    from_city TEXT NOT NULL,
    to_city TEXT NOT NULL,
    transport TEXT NOT NULL DEFAULT 'all',
    created_at REAL NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_recent_unique
    ON recent_routes(user_id, from_city, to_city);
"""


async def _connect() -> aiosqlite.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    return db


async def init_db() -> None:
    db = await _connect()
    try:
        await db.executescript(SCHEMA)
        await db.commit()
    finally:
        await db.close()


async def get_kv(key: str) -> str | None:
    db = await _connect()
    try:
        cursor = await db.execute("SELECT value FROM kv WHERE key = ?", (key,))
        row = await cursor.fetchone()
        return str(row["value"]) if row else None
    finally:
        await db.close()


async def set_kv(key: str, value: str) -> None:
    db = await _connect()
    try:
        await db.execute(
            """
            INSERT INTO kv(key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value,
                                           updated_at = excluded.updated_at
            """,
            (key, value, time.time()),
        )
        await db.commit()
    finally:
        await db.close()


async def get_owner() -> int | None:
    value = await get_kv("owner_id")
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


async def set_owner(user_id: int) -> None:
    await set_kv("owner_id", str(user_id))


async def save_search(
    token: str,
    trips: list[Trip],
    meta: dict[str, Any] | None = None,
) -> None:
    payload = json.dumps(
        {
            "trips": [trip_to_dict(trip) for trip in trips],
            "meta": meta or {},
        },
        ensure_ascii=False,
    )
    db = await _connect()
    try:
        await db.execute(
            "INSERT OR REPLACE INTO searches(token, payload, created_at) VALUES (?, ?, ?)",
            (token, payload, time.time()),
        )
        await db.commit()
    finally:
        await db.close()


async def get_search(token: str, ttl: int = 3600) -> list[Trip] | None:
    data = await _get_search_payload(token, ttl)
    if data is None:
        return None
    items = data.get("trips", []) if isinstance(data, dict) else data
    from .serialization import trip_from_dict

    return [trip_from_dict(item) for item in items]


async def get_search_meta(token: str, ttl: int = 3600) -> dict[str, Any]:
    data = await _get_search_payload(token, ttl)
    if isinstance(data, dict):
        meta = data.get("meta", {})
        return meta if isinstance(meta, dict) else {}
    return {}


async def _get_search_payload(token: str, ttl: int) -> Any | None:
    db = await _connect()
    try:
        cursor = await db.execute(
            "SELECT payload, created_at FROM searches WHERE token = ?", (token,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        if time.time() - float(row["created_at"]) > ttl:
            return None
        return json.loads(row["payload"])
    finally:
        await db.close()


async def add_watch(user_id: int, trip: Trip, on_date: str) -> int:
    db = await _connect()
    try:
        cursor = await db.execute(
            """
            SELECT id FROM watches
            WHERE user_id = ? AND source = ? AND trip_key = ? AND active = 1
            """,
            (user_id, trip.source, trip.trip_key),
        )
        existing = await cursor.fetchone()
        if existing:
            return int(existing["id"])

        cursor = await db.execute(
            """
            INSERT INTO watches(
                user_id, source, trip_key, from_city, to_city, on_date,
                departure, label, active, last_seats, last_checked, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                user_id,
                trip.source,
                trip.trip_key,
                trip.from_city,
                trip.to_city,
                on_date,
                trip.departure.isoformat(),
                trip_label(trip),
                trip.total_seats,
                time.time(),
                time.time(),
            ),
        )
        await db.commit()
        return int(cursor.lastrowid)
    finally:
        await db.close()


async def list_watches(user_id: int) -> list[dict[str, Any]]:
    db = await _connect()
    try:
        cursor = await db.execute(
            "SELECT * FROM watches WHERE user_id = ? AND active = 1 ORDER BY departure",
            (user_id,),
        )
        return [dict(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


async def get_active_watches() -> list[dict[str, Any]]:
    db = await _connect()
    try:
        cursor = await db.execute(
            "SELECT * FROM watches WHERE active = 1 ORDER BY departure"
        )
        return [dict(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


async def deactivate_watch(watch_id: int, user_id: int | None = None) -> None:
    db = await _connect()
    try:
        if user_id is None:
            await db.execute("UPDATE watches SET active = 0 WHERE id = ?", (watch_id,))
        else:
            await db.execute(
                "UPDATE watches SET active = 0 WHERE id = ? AND user_id = ?",
                (watch_id, user_id),
            )
        await db.commit()
    finally:
        await db.close()


async def pause_watch(watch_id: int, seats: int | None = None) -> None:
    db = await _connect()
    try:
        await db.execute(
            "UPDATE watches SET active = 0, last_seats = ?, notified_at = ? WHERE id = ?",
            (seats, time.time(), watch_id),
        )
        await db.commit()
    finally:
        await db.close()


async def resume_watch(watch_id: int) -> None:
    db = await _connect()
    try:
        await db.execute(
            "UPDATE watches SET active = 1, notified_at = NULL WHERE id = ?",
            (watch_id,),
        )
        await db.commit()
    finally:
        await db.close()


async def update_watch_checked(watch_id: int, seats: int | None) -> None:
    db = await _connect()
    try:
        await db.execute(
            "UPDATE watches SET last_seats = ?, last_checked = ? WHERE id = ?",
            (seats, time.time(), watch_id),
        )
        await db.commit()
    finally:
        await db.close()


async def is_watch_active(watch_id: int) -> bool:
    db = await _connect()
    try:
        cursor = await db.execute(
            "SELECT active FROM watches WHERE id = ?",
            (watch_id,),
        )
        row = await cursor.fetchone()
        return bool(row and row["active"])
    finally:
        await db.close()


async def deactivate_all_watches(user_id: int) -> int:
    db = await _connect()
    try:
        cursor = await db.execute(
            "UPDATE watches SET active = 0 WHERE user_id = ? AND active = 1",
            (user_id,),
        )
        await db.commit()
        return int(cursor.rowcount or 0)
    finally:
        await db.close()


async def expire_watches(now: datetime | None = None) -> None:
    now = now or datetime.now()
    db = await _connect()
    try:
        await db.execute(
            "UPDATE watches SET active = 0 WHERE active = 1 AND departure < ?",
            (now.isoformat(),),
        )
        await db.commit()
    finally:
        await db.close()


async def save_recent_route(
    user_id: int,
    from_city: str,
    to_city: str,
    transport: str = "all",
) -> None:
    db = await _connect()
    try:
        await db.execute(
            """
            INSERT INTO recent_routes(user_id, from_city, to_city, transport, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, from_city, to_city) DO UPDATE SET
                transport = excluded.transport,
                created_at = excluded.created_at
            """,
            (user_id, from_city, to_city, transport, time.time()),
        )
        await db.execute(
            """
            DELETE FROM recent_routes
            WHERE user_id = ?
              AND id NOT IN (
                  SELECT id FROM recent_routes
                  WHERE user_id = ?
                  ORDER BY created_at DESC
                  LIMIT 5
              )
            """,
            (user_id, user_id),
        )
        await db.commit()
    finally:
        await db.close()


async def get_recent_routes(user_id: int, limit: int = 5) -> list[dict[str, Any]]:
    db = await _connect()
    try:
        cursor = await db.execute(
            """
            SELECT * FROM recent_routes
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        return [dict(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


async def get_recent_route(route_id: int, user_id: int) -> dict[str, Any] | None:
    db = await _connect()
    try:
        cursor = await db.execute(
            "SELECT * FROM recent_routes WHERE id = ? AND user_id = ?",
            (route_id, user_id),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None
    finally:
        await db.close()
