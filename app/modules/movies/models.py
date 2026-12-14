from __future__ import annotations

from dataclasses import dataclass, field

IMAGE_BASE = "https://image.tmdb.org/t/p"


def poster_url(path: str | None, size: str = "w500") -> str | None:
    if not path:
        return None
    return f"{IMAGE_BASE}/{size}{path}"


@dataclass(slots=True)
class MovieHit:
    media_type: str
    tmdb_id: int
    title: str
    original_title: str
    year: int | None
    overview: str
    poster_path: str | None
    vote_average: float
    popularity: float
    score: float = 0.0
    aliases: list[str] = field(default_factory=list)
    director: str = ""

    @property
    def is_tv(self) -> bool:
        return self.media_type == "tv"

    @property
    def kind_label(self) -> str:
        return "сериал" if self.is_tv else "фильм"

    @property
    def poster(self) -> str | None:
        return poster_url(self.poster_path, "w342")


@dataclass(slots=True)
class MovieCard:
    media_type: str
    tmdb_id: int
    title: str
    original_title: str
    year: int | None
    genres: list[str]
    overview: str
    poster_path: str | None
    vote_average: float
    seasons: int | None = None
    my_rating: float | None = None
    in_watchlist: bool = False
    director: str = ""

    @property
    def is_tv(self) -> bool:
        return self.media_type == "tv"

    @property
    def kind_label(self) -> str:
        return "сериал" if self.is_tv else "фильм"

    @property
    def poster(self) -> str | None:
        return poster_url(self.poster_path, "w500")


@dataclass(slots=True)
class RatedItem:
    media_type: str
    tmdb_id: int
    title: str
    original_title: str
    year: int | None
    my_rating: float | None
    rated_at: str | None
    poster_path: str | None
    vote_average: float

    @property
    def is_tv(self) -> bool:
        return self.media_type == "tv"

    @property
    def kind_label(self) -> str:
        return "сериал" if self.is_tv else "фильм"

    @property
    def poster(self) -> str | None:
        return poster_url(self.poster_path, "w342")
