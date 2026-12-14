from __future__ import annotations

import pytest

from app.core import topic_guard, topics
from app.modules.movies import api
from app.modules.movies.formatting import (
    format_card,
    format_rated,
    format_search_results,
    items_txt,
    letterboxd_csv,
    to_letterboxd_rating,
)
from app.modules.movies.keyboards import (
    card_kb,
    items_kb,
    menu_kb,
    results_kb,
)
from app.modules.movies.models import MovieCard, MovieHit, RatedItem
from app.modules.movies.router import _parse_rating


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_normalize_and_extract_year() -> None:
    assert api.normalize("  Ёлка!  ") == "елка"
    assert api.extract_year("Начало 2010") == ("Начало", 2010)
    assert api.extract_year("1917") == ("1917", None)
    assert api.extract_year("Начало (2010)") == ("Начало", 2010)
    assert api.extract_year("Начало") == ("Начало", None)


def test_title_score_ranking() -> None:
    tokens = {"начало"}
    exact = api._title_score("начало", "начало", tokens)
    partial = api._title_score("начало времен", "начало", tokens)
    typo = api._title_score("интерстеллар", "интерстелар", {"интерстелар"})
    assert exact > partial > 0
    assert typo > 45


@pytest.mark.asyncio
async def test_smart_search_prefers_matching_year(monkeypatch) -> None:
    async def fake_get(path, params=None):
        if path != "/search/multi":
            return {}
        if params["language"] == "ru-RU":
            return {
                "results": [
                    {
                        "media_type": "tv",
                        "id": 2,
                        "name": "Начало",
                        "original_name": "Beginning",
                        "first_air_date": "2019-01-01",
                        "popularity": 10,
                        "vote_average": 6.0,
                    },
                    {
                        "media_type": "movie",
                        "id": 1,
                        "title": "Начало",
                        "original_title": "Inception",
                        "release_date": "2010-07-16",
                        "popularity": 100,
                        "vote_average": 8.4,
                        "poster_path": "/x.jpg",
                    },
                ]
            }
        return {
            "results": [
                {
                    "media_type": "movie",
                    "id": 1,
                    "title": "Inception",
                    "original_title": "Inception",
                    "release_date": "2010-07-16",
                    "popularity": 100,
                    "vote_average": 8.4,
                }
            ]
        }

    monkeypatch.setattr(api, "_tmdb_get", fake_get)
    hits = await api.smart_search("Начало 2010")
    assert hits
    assert hits[0].tmdb_id == 1
    assert hits[0].year == 2010
    assert hits[0].kind_label == "фильм"


@pytest.mark.asyncio
async def test_smart_search_retries_without_yo(monkeypatch) -> None:
    queries: list[str] = []

    async def fake_get(path, params=None):
        if path != "/search/multi":
            return {}
        queries.append(params["query"])
        if "ё" in params["query"]:
            return {"results": []}
        if params["language"] == "ru-RU":
            return {
                "results": [
                    {
                        "media_type": "movie",
                        "id": 458506,
                        "title": "На колесах",
                        "original_title": "Tour de Pharmacy",
                        "release_date": "2017-07-08",
                        "popularity": 20,
                        "vote_average": 6.0,
                    }
                ]
            }
        return {"results": []}

    monkeypatch.setattr(api, "_tmdb_get", fake_get)
    hits = await api.smart_search("На колёсах 2017")
    assert hits and hits[0].tmdb_id == 458506
    assert "На колёсах" in queries
    assert "На колесах" in queries


@pytest.mark.asyncio
async def test_smart_search_tolerates_typo(monkeypatch) -> None:
    async def fake_get(path, params=None):
        if path != "/search/multi":
            return {}
        if params["language"] == "ru-RU":
            return {
                "results": [
                    {
                        "media_type": "movie",
                        "id": 157336,
                        "title": "Интерстеллар",
                        "original_title": "Interstellar",
                        "release_date": "2014-11-05",
                        "popularity": 80,
                        "vote_average": 8.4,
                    }
                ]
            }
        return {"results": []}

    monkeypatch.setattr(api, "_tmdb_get", fake_get)
    hits = await api.smart_search("Интерстелар")
    assert hits and hits[0].tmdb_id == 157336


@pytest.mark.asyncio
async def test_get_card_fills_rating_watchlist_and_director(monkeypatch) -> None:
    async def fake_get(path, params=None):
        if path == "/movie/1":
            return {
                "title": "Начало",
                "original_title": "Inception",
                "release_date": "2010-07-16",
                "genres": [{"name": "Фантастика"}],
                "overview": "Описание",
                "poster_path": "/p.jpg",
                "vote_average": 8.4,
                "credits": {
                    "crew": [
                        {"job": "Director", "name": "Кристофер Нолан"},
                        {"job": "Producer", "name": "Эмма Томас"},
                    ]
                },
            }
        if path == "/movie/1/account_states":
            return {"rated": {"value": 8.5}, "watchlist": True}
        return {}

    monkeypatch.setattr(api, "_tmdb_get", fake_get)
    monkeypatch.setattr("app.modules.movies.api.settings.tmdb_session_id", "sess")
    card = await api.get_card("movie", 1)
    assert card.title == "Начало"
    assert card.year == 2010
    assert card.genres == ["Фантастика"]
    assert card.my_rating == 8.5
    assert card.in_watchlist is True
    assert card.director == "Кристофер Нолан"
    assert "Режиссёр: Кристофер Нолан" in format_card(card)


@pytest.mark.asyncio
async def test_attach_directors_for_movie_and_tv(monkeypatch) -> None:
    async def fake_get(path, params=None):
        if path == "/movie/1/credits":
            return {
                "crew": [
                    {"job": "Director", "name": "Кристофер Нолан"},
                    {"job": "Director", "name": "Второй Режиссёр"},
                ]
            }
        if path == "/tv/2":
            return {"created_by": [{"name": "Винс Гиллиган"}]}
        return {}

    monkeypatch.setattr(api, "_tmdb_get", fake_get)
    movie = MovieHit(
        media_type="movie",
        tmdb_id=1,
        title="Начало",
        original_title="Inception",
        year=2010,
        overview="",
        poster_path=None,
        vote_average=8.4,
        popularity=100,
    )
    tv = MovieHit(
        media_type="tv",
        tmdb_id=2,
        title="Во все тяжкие",
        original_title="Breaking Bad",
        year=2008,
        overview="",
        poster_path=None,
        vote_average=8.9,
        popularity=90,
    )
    await api.attach_directors([movie, tv])
    assert movie.director == "Кристофер Нолан, Второй Режиссёр"
    assert tv.director == "Винс Гиллиган"
    text = format_search_results([movie, tv])
    assert "реж.: Кристофер Нолан" in text
    assert "создатель: Винс Гиллиган" in text


def test_parse_rating() -> None:
    assert _parse_rating("8") == 8.0
    assert _parse_rating("8,5") == 8.5
    assert _parse_rating("8.5") == 8.5
    assert _parse_rating("0.5") == 0.5
    assert _parse_rating("10") == 10.0
    assert _parse_rating("10.5") is None
    assert _parse_rating("0") is None
    assert _parse_rating("8.25") is None
    assert _parse_rating("abc") is None


def test_letterboxd_rating_conversion() -> None:
    assert to_letterboxd_rating(10) == "5"
    assert to_letterboxd_rating(8) == "4"
    assert to_letterboxd_rating(8.5) == "4.5"
    assert to_letterboxd_rating(7) == "3.5"
    assert to_letterboxd_rating(0.5) == "0.5"
    assert to_letterboxd_rating(None) == ""


def test_letterboxd_csv_skips_series() -> None:
    items = [
        RatedItem(
            media_type="movie",
            tmdb_id=1,
            title="Начало",
            original_title="Inception",
            year=2010,
            my_rating=8.5,
            rated_at="2026-12-01T10:00:00Z",
            poster_path=None,
            vote_average=8.4,
        ),
        RatedItem(
            media_type="tv",
            tmdb_id=2,
            title="Сериал",
            original_title="Show",
            year=2020,
            my_rating=9.0,
            rated_at="2026-12-01T10:00:00Z",
            poster_path=None,
            vote_average=8.0,
        ),
    ]
    text = letterboxd_csv(items).decode("utf-8")
    assert "tmdbID,Title,Year,Rating,WatchedDate" in text
    assert "1,Inception,2010,4.5,2026-12-01" in text
    assert "Show" not in text


def test_movie_keyboards() -> None:
    menu = _callbacks(menu_kb())
    assert {
        "movies:search",
        "movies:rated",
        "movies:watchlist",
        "movies:export",
    } <= menu

    hit = MovieHit(
        media_type="movie",
        tmdb_id=1,
        title="Начало",
        original_title="Inception",
        year=2010,
        overview="",
        poster_path=None,
        vote_average=8.4,
        popularity=100,
    )
    assert "movies:pick:movie:1" in _callbacks(results_kb([hit]))

    card = MovieCard(
        media_type="movie",
        tmdb_id=1,
        title="Начало",
        original_title="Inception",
        year=2010,
        genres=["Фантастика"],
        overview="Описание",
        poster_path=None,
        vote_average=8.4,
        my_rating=8.5,
    )
    assert "movies:watch:movie:1" in _callbacks(card_kb(card))
    assert "movies:unwatch:movie:1" in _callbacks(
        card_kb(
            MovieCard(
                media_type="movie",
                tmdb_id=1,
                title="Начало",
                original_title="Inception",
                year=2010,
                genres=[],
                overview="",
                poster_path=None,
                vote_average=0,
                in_watchlist=True,
            )
        )
    )

    rated_item = RatedItem(
        media_type="movie",
        tmdb_id=1,
        title="Начало",
        original_title="Inception",
        year=2010,
        my_rating=8.5,
        rated_at=None,
        poster_path=None,
        vote_average=8.4,
    )
    assert "movies:pick:movie:1" in _callbacks(items_kb([rated_item]))
    assert "movies:rated_file" in _callbacks(items_kb([rated_item], show_rating=True))
    assert "movies:watchlist_file" in _callbacks(
        items_kb([rated_item], show_rating=False)
    )


def test_card_and_list_formatting() -> None:
    card = MovieCard(
        media_type="tv",
        tmdb_id=2,
        title="Сериал",
        original_title="Show",
        year=2020,
        genres=["Драма"],
        overview="Длинное описание " * 100,
        poster_path=None,
        vote_average=8.0,
        seasons=2,
        my_rating=9.0,
        in_watchlist=True,
    )
    text = format_card(card, overview_limit=50)
    assert "Сериал" in text
    assert "сериал" in text
    assert "2 сез." in text
    assert "TMDB: 8.0" in text
    assert "Моя оценка: <b>9</b>" in text
    assert "Хочу посмотреть" in text
    assert "…" in text

    item = RatedItem(
        media_type="movie",
        tmdb_id=1,
        title="Начало",
        original_title="Inception",
        year=2010,
        my_rating=8.5,
        rated_at=None,
        poster_path=None,
        vote_average=8.4,
    )
    listing = format_rated([item])
    assert "Мои оценки" in listing
    assert "8.5" in listing
    assert "Начало" in listing


def test_rated_shows_only_latest_30_and_full_file() -> None:
    items = [
        RatedItem(
            media_type="movie",
            tmdb_id=index,
            title=f"Фильм {index}",
            original_title=f"Movie {index}",
            year=2000 + index,
            my_rating=float(index % 10 + 1),
            rated_at=f"2026-01-{index:02d}T10:00:00Z",
            poster_path=None,
            vote_average=7.0,
        )
        for index in range(35, 0, -1)
    ]
    listing = format_rated(items)
    assert "Мои оценки" in listing
    assert "35 · последние 30" in listing
    assert "…и ещё" not in listing
    assert "Фильм 1 (" not in listing
    assert "Фильм 5 (" not in listing
    assert "Фильм 35" in listing
    assert "Фильм 6 (" in listing

    data = items_txt(items).decode("utf-8")
    assert "Мои оценки — 35" in data
    assert "Фильм 1 (" in data
    assert "Фильм 35" in data
    assert data.count("Фильм ") == 35


@pytest.mark.asyncio
async def test_rated_items_sorted_newest_first(monkeypatch) -> None:
    async def fake_get(path, params=None):
        if path.endswith("/rated/movies"):
            return {
                "results": [
                    {"id": 1, "title": "Старый", "rating": 7, "rated_at": "2026-01-01T00:00:00Z"},
                    {"id": 2, "title": "Новый", "rating": 8, "rated_at": "2026-12-01T00:00:00Z"},
                ],
                "total_pages": 1,
            }
        return {"results": [], "total_pages": 1}

    monkeypatch.setattr(api, "_tmdb_get", fake_get)
    monkeypatch.setattr("app.modules.movies.api.settings.tmdb_session_id", "sess")
    monkeypatch.setattr("app.modules.movies.api.settings.tmdb_account_id", "1")
    items = await api.rated_items()
    assert [item.title for item in items] == ["Новый", "Старый"]


def test_movie_commands_and_callbacks_map_to_topic() -> None:
    assert topic_guard.command_target("movies") == topics.MOVIES
    assert topic_guard.command_target("movies_export") == topics.MOVIES
    assert topic_guard.callback_target("movies:pick:movie:1") == topics.MOVIES
    assert topic_guard.callback_target("menu:movies") == topics.MOVIES
