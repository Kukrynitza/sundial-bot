from __future__ import annotations

import asyncio
import logging
import math
import re
from difflib import SequenceMatcher

import httpx

from app.core.config import settings
from app.core.http import request_json

from .models import MovieCard, MovieHit, RatedItem

log = logging.getLogger(__name__)

API_BASE = "https://api.themoviedb.org/3"
LANGUAGE = "ru-RU"

_STOPWORDS = {
    "фильм",
    "фильмы",
    "кино",
    "сериал",
    "сериалы",
    "смотреть",
    "онлайн",
    "год",
    "года",
}
_YEAR_END_RE = re.compile(r"\s*\(?\b(19\d{2}|20\d{2})\)?\s*$")

_account_cache = ""


class TmdbError(RuntimeError):
    """Ошибка TMDB."""


async def _tmdb_request(
    method: str,
    path: str,
    *,
    params: dict | None = None,
    json_body: dict | None = None,
) -> dict:
    if not settings.tmdb_api_key:
        raise TmdbError("TMDB не настроен: добавь TMDB_API_KEY")
    query = {"api_key": settings.tmdb_api_key}
    if params:
        query.update({k: v for k, v in params.items() if v is not None})

    try:
        response = await request_json(
            method,
            f"{API_BASE}{path}",
            params=query,
            json=json_body,
            timeout=30,
        )
        data = response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 401:
            raise TmdbError(
                "TMDB: неверный ключ или сессия. Проверь TMDB_API_KEY и TMDB_SESSION_ID"
            ) from exc
        if status == 404:
            raise TmdbError("TMDB: не найдено") from exc
        if status == 429:
            raise TmdbError("TMDB: слишком много запросов, попробуй позже") from exc
        raise TmdbError(f"TMDB вернул ошибку {status}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise TmdbError("TMDB временно недоступен") from exc
    return data if isinstance(data, dict) else {}


async def _tmdb_get(path: str, params: dict | None = None) -> dict:
    return await _tmdb_request("GET", path, params=params)


async def _tmdb_post(
    path: str,
    params: dict | None = None,
    json_body: dict | None = None,
) -> dict:
    return await _tmdb_request("POST", path, params=params, json_body=json_body)


async def _tmdb_delete(path: str, params: dict | None = None) -> dict:
    return await _tmdb_request("DELETE", path, params=params)


def normalize(text: str) -> str:
    value = (text or "").lower().replace("ё", "е")
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def extract_year(text: str) -> tuple[str, int | None]:
    raw = " ".join((text or "").split())
    match = _YEAR_END_RE.search(raw)
    if match:
        before = raw[: match.start()].strip()
        if before:
            return before, int(match.group(1))
    return raw, None


def _clean_search_text(text: str) -> str:
    parts = [part for part in text.split() if normalize(part) not in _STOPWORDS]
    return " ".join(parts) or text


def _query_variants(text: str) -> list[str]:
    variants = [text]
    plain = text.replace("ё", "е").replace("Ё", "Е")
    if plain != text:
        variants.append(plain)
    return variants


def _parse_year(value: object) -> int | None:
    if not value:
        return None
    try:
        return int(str(value)[:4])
    except ValueError:
        return None


def _hit_from_raw(raw: dict) -> MovieHit | None:
    media_type = str(raw.get("media_type") or "")
    if media_type not in {"movie", "tv"}:
        return None
    title = str(raw.get("title") or raw.get("name") or "").strip()
    original = str(
        raw.get("original_title") or raw.get("original_name") or title
    ).strip()
    date_value = raw.get("release_date") or raw.get("first_air_date")
    return MovieHit(
        media_type=media_type,
        tmdb_id=int(raw.get("id") or 0),
        title=title,
        original_title=original,
        year=_parse_year(date_value),
        overview=str(raw.get("overview") or ""),
        poster_path=raw.get("poster_path"),
        vote_average=float(raw.get("vote_average") or 0),
        popularity=float(raw.get("popularity") or 0),
        aliases=[title, original],
    )


async def _search_lang(query: str, language: str) -> list[dict]:
    data = await _tmdb_get(
        "/search/multi",
        {
            "query": query,
            "language": language,
            "include_adult": "false",
            "page": 1,
        },
    )
    results = data.get("results") or []
    return [item for item in results if isinstance(item, dict)]


def _merge_results(
    ru_results: list[dict],
    en_results: list[dict],
) -> list[MovieHit]:
    merged: dict[tuple[str, int], MovieHit] = {}
    for raw in (*ru_results, *en_results):
        hit = _hit_from_raw(raw)
        if hit is None or not hit.tmdb_id:
            continue
        key = (hit.media_type, hit.tmdb_id)
        existing = merged.get(key)
        if existing is None:
            merged[key] = hit
            continue
        for alias in (hit.title, hit.original_title):
            if alias and alias not in existing.aliases:
                existing.aliases.append(alias)
    return list(merged.values())


def _title_score(
    title_norm: str,
    query_norm: str,
    query_tokens: set[str],
) -> float:
    if not title_norm or not query_norm:
        return 0.0
    if title_norm == query_norm:
        return 100.0
    if title_norm.startswith(query_norm):
        return 85.0
    if query_norm in title_norm:
        return 75.0
    if title_norm in query_norm:
        return 70.0

    title_tokens = set(title_norm.split())
    overlap = len(query_tokens & title_tokens)
    coverage = overlap / max(1, len(query_tokens))
    score = 55.0 * coverage
    if query_tokens and query_tokens <= title_tokens:
        score = max(score, 65.0)
    ratio = SequenceMatcher(None, query_norm, title_norm).ratio()
    score = max(score, ratio * 60.0)
    return score


def _score_hit(
    hit: MovieHit,
    query_norm: str,
    query_tokens: set[str],
    year: int | None,
) -> float:
    names = {hit.title, hit.original_title, *hit.aliases}
    best = 0.0
    for name in names:
        norm = normalize(name)
        if not norm:
            continue
        best = max(best, _title_score(norm, query_norm, query_tokens))

    score = best
    if year is not None and hit.year is not None:
        if hit.year == year:
            score += 15.0
        else:
            score -= 5.0
    score += min(5.0, math.log10(max(hit.popularity, 0.0) + 1.0) * 1.5)
    hit.score = round(score, 2)
    return hit.score


async def _raw_search(query: str) -> list[dict]:
    ru, en = await asyncio.gather(
        _search_lang(query, "ru-RU"),
        _search_lang(query, "en-US"),
    )
    return ru + en


async def smart_search(query: str, *, limit: int = 5) -> list[MovieHit]:
    raw = " ".join((query or "").split())
    if not raw:
        return []

    text, year = extract_year(raw)
    search_text = _clean_search_text(text)
    query_norm = normalize(search_text) or normalize(text)
    query_tokens = {
        token
        for token in query_norm.split()
        if token not in _STOPWORDS and len(token) >= 2
    }
    if not query_tokens:
        query_tokens = set(query_norm.split())

    batches = await asyncio.gather(
        *(_raw_search(variant) for variant in _query_variants(search_text))
    )
    hits = _merge_results(
        [raw for batch in batches for raw in batch],
        [],
    )
    for hit in hits:
        _score_hit(hit, query_norm, query_tokens, year)
    hits.sort(key=lambda item: (item.score, item.popularity), reverse=True)

    good = [hit for hit in hits if hit.score >= 25.0]
    if good:
        return good[:limit]

    words = sorted(
        (
            word
            for word in query_norm.split()
            if len(word) >= 3 and word not in _STOPWORDS
        ),
        key=len,
        reverse=True,
    )
    seen = {(hit.media_type, hit.tmdb_id) for hit in hits}
    for word in words[:2]:
        more_ru = await _search_lang(word, "ru-RU")
        more_en = await _search_lang(word, "en-US")
        for hit in _merge_results(more_ru, more_en):
            key = (hit.media_type, hit.tmdb_id)
            if key in seen:
                continue
            seen.add(key)
            _score_hit(hit, query_norm, query_tokens, year)
            hits.append(hit)

    hits.sort(key=lambda item: (item.score, item.popularity), reverse=True)
    return [hit for hit in hits if hit.score >= 1.0][:limit]


def _media_path(media_type: str, tmdb_id: int) -> str:
    kind = "tv" if media_type == "tv" else "movie"
    return f"/{kind}/{int(tmdb_id)}"


def _director_from_crew(crew: object) -> str:
    if not isinstance(crew, list):
        return ""
    names: list[str] = []
    for member in crew:
        if not isinstance(member, dict) or member.get("job") != "Director":
            continue
        name = str(member.get("name") or "").strip()
        if name and name not in names:
            names.append(name)
    return ", ".join(names[:2])


def _creators_from_details(data: dict) -> str:
    creators = data.get("created_by")
    if not isinstance(creators, list):
        return ""
    names: list[str] = []
    for creator in creators:
        if not isinstance(creator, dict):
            continue
        name = str(creator.get("name") or "").strip()
        if name and name not in names:
            names.append(name)
    return ", ".join(names[:2])


async def _director_for(media_type: str, tmdb_id: int) -> str:
    if media_type == "tv":
        data = await _tmdb_get(
            _media_path("tv", tmdb_id),
            {"language": LANGUAGE},
        )
        return _creators_from_details(data)
    data = await _tmdb_get(
        f"{_media_path('movie', tmdb_id)}/credits",
        {"language": LANGUAGE},
    )
    return _director_from_crew(data.get("crew"))


async def attach_directors(hits: list[MovieHit]) -> None:
    """Дописывает режиссёра/создателя в результаты поиска (без падений)."""

    async def fill(hit: MovieHit) -> None:
        try:
            hit.director = await _director_for(hit.media_type, hit.tmdb_id)
        except TmdbError:
            log.debug("Не удалось получить режиссёра для %s", hit.tmdb_id)

    await asyncio.gather(*(fill(hit) for hit in hits))


async def _account_state(
    media_type: str,
    tmdb_id: int,
) -> tuple[float | None, bool]:
    session = settings.tmdb_session_id
    if not session:
        return None, False
    try:
        data = await _tmdb_get(
            f"{_media_path(media_type, tmdb_id)}/account_states",
            {"session_id": session},
        )
    except TmdbError:
        return None, False

    rated = data.get("rated")
    value: float | None = None
    if isinstance(rated, dict) and rated.get("value") is not None:
        try:
            value = float(rated["value"])
        except (TypeError, ValueError):
            value = None
    return value, bool(data.get("watchlist"))


async def get_card(media_type: str, tmdb_id: int) -> MovieCard:
    params = {"language": LANGUAGE}
    if media_type != "tv":
        params["append_to_response"] = "credits"
    data = await _tmdb_get(_media_path(media_type, tmdb_id), params)
    is_tv = media_type == "tv"
    if is_tv:
        director = _creators_from_details(data)
    else:
        credits = data.get("credits")
        crew = credits.get("crew") if isinstance(credits, dict) else None
        director = _director_from_crew(crew)
    title = str(data.get("name" if is_tv else "title") or "").strip()
    original = str(
        data.get("original_name" if is_tv else "original_title") or title
    ).strip()
    date_value = data.get("first_air_date" if is_tv else "release_date")
    genres = [
        str(item.get("name"))
        for item in (data.get("genres") or [])
        if isinstance(item, dict) and item.get("name")
    ]
    seasons = None
    if is_tv and data.get("number_of_seasons") is not None:
        seasons = int(data["number_of_seasons"])

    my_rating, in_watchlist = await _account_state(media_type, tmdb_id)
    return MovieCard(
        media_type=media_type,
        tmdb_id=int(tmdb_id),
        title=title,
        original_title=original,
        year=_parse_year(date_value),
        genres=genres,
        overview=str(data.get("overview") or ""),
        poster_path=data.get("poster_path"),
        vote_average=float(data.get("vote_average") or 0),
        seasons=seasons,
        my_rating=my_rating,
        in_watchlist=in_watchlist,
        director=director,
    )


def _require_session() -> str:
    session = settings.tmdb_session_id
    if not session:
        raise TmdbError("TMDB не настроен: добавь TMDB_SESSION_ID")
    return session


async def account_id() -> str:
    if settings.tmdb_account_id:
        return settings.tmdb_account_id
    global _account_cache
    if _account_cache:
        return _account_cache
    session = _require_session()
    data = await _tmdb_get("/account", {"session_id": session})
    value = str(data.get("id") or "")
    if not value:
        raise TmdbError("TMDB не вернул ID аккаунта")
    _account_cache = value
    return value


async def rate(media_type: str, tmdb_id: int, value: float) -> None:
    session = _require_session()
    await _tmdb_post(
        f"{_media_path(media_type, tmdb_id)}/rating",
        {"session_id": session},
        {"value": float(value)},
    )


async def set_watchlist(media_type: str, tmdb_id: int, add: bool) -> None:
    session = _require_session()
    account = await account_id()
    await _tmdb_post(
        f"/account/{account}/watchlist",
        {"session_id": session},
        {
            "media_type": "tv" if media_type == "tv" else "movie",
            "media_id": int(tmdb_id),
            "watchlist": bool(add),
        },
    )


async def _paginate(path: str, params: dict) -> list[dict]:
    items: list[dict] = []
    page = 1
    while page <= 20:
        data = await _tmdb_get(path, {**params, "page": page})
        results = data.get("results") or []
        items.extend(item for item in results if isinstance(item, dict))
        total_pages = int(data.get("total_pages") or 1)
        if page >= total_pages:
            break
        page += 1
    return items


def _rated_from_raw(raw: dict, media_type: str) -> RatedItem:
    title = str(raw.get("title") or raw.get("name") or "").strip()
    original = str(
        raw.get("original_title") or raw.get("original_name") or title
    ).strip()
    rating = raw.get("rating")
    try:
        my_rating = float(rating) if rating is not None else None
    except (TypeError, ValueError):
        my_rating = None
    return RatedItem(
        media_type=media_type,
        tmdb_id=int(raw.get("id") or 0),
        title=title,
        original_title=original,
        year=_parse_year(raw.get("release_date") or raw.get("first_air_date")),
        my_rating=my_rating,
        rated_at=raw.get("rated_at") or raw.get("created_at"),
        poster_path=raw.get("poster_path"),
        vote_average=float(raw.get("vote_average") or 0),
    )


async def rated_items() -> list[RatedItem]:
    session = _require_session()
    account = await account_id()
    common = {
        "session_id": session,
        "language": LANGUAGE,
        "sort_by": "created_at.desc",
    }
    movies = await _paginate(f"/account/{account}/rated/movies", common)
    tv = await _paginate(f"/account/{account}/rated/tv", common)
    items = [_rated_from_raw(raw, "movie") for raw in movies]
    items.extend(_rated_from_raw(raw, "tv") for raw in tv)
    items.sort(key=lambda item: item.rated_at or "", reverse=True)
    return items


async def watchlist_items() -> list[RatedItem]:
    session = _require_session()
    account = await account_id()
    common = {
        "session_id": session,
        "language": LANGUAGE,
        "sort_by": "created_at.desc",
    }
    movies = await _paginate(f"/account/{account}/watchlist/movies", common)
    tv = await _paginate(f"/account/{account}/watchlist/tv", common)
    items = [_rated_from_raw(raw, "movie") for raw in movies]
    items.extend(_rated_from_raw(raw, "tv") for raw in tv)
    items.sort(key=lambda item: item.rated_at or "", reverse=True)
    return items
