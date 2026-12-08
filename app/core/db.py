from __future__ import annotations

import os
import time
from pathlib import Path

import aiosqlite

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
DB_PATH = DATA_DIR / "bot.db"

CORE_SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);
"""


async def connect() -> aiosqlite.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    return db


async def init_core() -> None:
    db = await connect()
    try:
        await db.executescript(CORE_SCHEMA)
        await db.commit()
    finally:
        await db.close()


async def get_kv(key: str) -> str | None:
    db = await connect()
    try:
        cursor = await db.execute("SELECT value FROM kv WHERE key = ?", (key,))
        row = await cursor.fetchone()
        return str(row["value"]) if row else None
    finally:
        await db.close()


async def set_kv(key: str, value: str) -> None:
    db = await connect()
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
