from __future__ import annotations

from . import storage
from .config import settings

_cached_owner: int | None = None


async def get_owner_id() -> int | None:
    """Владелец: OWNER_ID из .env, иначе первый ALLOWED_USER_IDS, иначе из БД."""
    global _cached_owner

    if settings.owner_id:
        return settings.owner_id
    if settings.allowed_ids:
        return sorted(settings.allowed_ids)[0]
    if _cached_owner is not None:
        return _cached_owner

    _cached_owner = await storage.get_owner()
    return _cached_owner


async def claim_owner(user_id: int) -> int:
    """Первый /start становится владельцем, если владелец ещё не задан."""
    global _cached_owner

    owner = await get_owner_id()
    if owner is None:
        await storage.set_owner(user_id)
        _cached_owner = user_id
        return user_id
    return owner


async def is_owner(user_id: int) -> bool:
    owner = await get_owner_id()
    return owner is not None and user_id == owner
