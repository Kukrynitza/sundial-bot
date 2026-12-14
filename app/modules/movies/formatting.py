from __future__ import annotations

import csv
import html
import io
import math

from .models import MovieCard, MovieHit, RatedItem


def _esc(value: object) -> str:
    return html.escape(str(value or ""))


def format_card(card: MovieCard, overview_limit: int = 450) -> str:
    title_line = f"🎬 <b>{_esc(card.title)}</b>"
    if card.year:
        title_line += f" ({card.year})"
    meta = [card.kind_label]
    if card.is_tv and card.seasons:
        meta.append(f"{card.seasons} сез.")
    lines = [title_line, " · ".join(meta)]
    if card.genres:
        lines.append("🎭 " + ", ".join(_esc(genre) for genre in card.genres))
    lines.append(f"⭐ TMDB: {card.vote_average:.1f}")
    if card.my_rating is not None:
        lines.append(f"✍️ Моя оценка: <b>{card.my_rating:g}</b>")
    else:
        lines.append("✍️ Моя оценка: нет")
    if card.in_watchlist:
        lines.append("🕒 В списке «Хочу посмотреть»")

    overview = (card.overview or "").strip()
    if overview:
        if len(overview) > overview_limit:
            overview = overview[: overview_limit - 1] + "…"
        lines.extend(["", _esc(overview)])

    lines.extend(["", "Напиши оценку от 0.5 до 10 (например 8 или 8,5)."])
    return "\n".join(lines)


def format_search_results(hits: list[MovieHit]) -> str:
    lines = ["🔍 <b>Нашёл:</b>", "Выбери правильный вариант:"]
    for index, hit in enumerate(hits, 1):
        year = f" ({hit.year})" if hit.year else ""
        lines.append(f"{index}. {_esc(hit.title)}{year} · {hit.kind_label}")
    return "\n".join(lines)


def format_rated(items: list[RatedItem], *, limit: int = 30) -> str:
    lines = [f"📝 <b>Мои оценки</b> · {len(items)}"]
    if not items:
        lines.extend(["", "Пока ничего не оценено."])
        return "\n".join(lines)
    lines.append("")
    for item in items[:limit]:
        year = f" ({item.year})" if item.year else ""
        rating = f"{item.my_rating:g}" if item.my_rating is not None else "—"
        lines.append(
            f"• <b>{rating}</b> — {_esc(item.title)}{year} · {item.kind_label}"
        )
    if len(items) > limit:
        lines.append(f"\n…и ещё {len(items) - limit}")
    return "\n".join(lines)


def format_watchlist(items: list[RatedItem], *, limit: int = 30) -> str:
    lines = [f"🕒 <b>Хочу посмотреть</b> · {len(items)}"]
    if not items:
        lines.extend(["", "Список пуст."])
        return "\n".join(lines)
    lines.append("")
    for item in items[:limit]:
        year = f" ({item.year})" if item.year else ""
        lines.append(f"• {_esc(item.title)}{year} · {item.kind_label}")
    if len(items) > limit:
        lines.append(f"\n…и ещё {len(items) - limit}")
    return "\n".join(lines)


def to_letterboxd_rating(value: float | None) -> str:
    if value is None:
        return ""
    stars = max(0.5, min(5.0, float(value) / 2.0))
    rounded = math.floor(stars * 2.0 + 0.5) / 2.0
    return f"{rounded:g}"


def _watched_date(value: str | None) -> str:
    text = str(value or "")
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return ""


def letterboxd_csv(items: list[RatedItem]) -> bytes:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["tmdbID", "Title", "Year", "Rating", "WatchedDate"])
    for item in items:
        if item.media_type != "movie" or item.my_rating is None:
            continue
        writer.writerow(
            [
                item.tmdb_id,
                item.original_title or item.title,
                item.year or "",
                to_letterboxd_rating(item.my_rating),
                _watched_date(item.rated_at),
            ]
        )
    return output.getvalue().encode("utf-8")
