from __future__ import annotations

from dataclasses import dataclass, field

from .models import Trip


@dataclass(slots=True)
class SearchResult:
    trips: list[Trip]
    errors: dict[str, str] = field(default_factory=dict)
