from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

Transport = Literal["train", "bus"]
Source = Literal["pass_rw", "atlasbus"]


@dataclass(slots=True)
class SeatOption:
    label: str
    seats: int | None
    price: Decimal | None
    currency: str | None = None
    car_type: str | None = None


@dataclass(slots=True)
class Trip:
    source: Source
    transport: Transport
    from_city: str
    to_city: str
    departure: datetime
    arrival: datetime
    duration: timedelta
    carrier: str | None
    options: list[SeatOption]
    buy_url: str
    trip_key: str
    trip_number: str | None = None
    raw: dict[str, Any] | None = field(default=None, repr=False)

    @property
    def min_price(self) -> Decimal | None:
        prices = [o.price for o in self.options if o.price is not None]
        return min(prices) if prices else None

    @property
    def currency(self) -> str | None:
        for option in self.options:
            if option.price is not None and option.currency:
                return option.currency
        return None

    @property
    def total_seats(self) -> int | None:
        known = [o.seats for o in self.options if o.seats is not None]
        return sum(known) if known else None

    @property
    def has_seats(self) -> bool:
        return any((o.seats or 0) > 0 for o in self.options)

    @property
    def is_sold_out(self) -> bool:
        return not self.has_seats


@dataclass(slots=True)
class Journey:
    legs: list[Trip]
    transfer_cities: list[str]
    total_duration: timedelta
    total_price: Decimal | None
    currency: str | None
    min_seats: int | None

    @property
    def transfers(self) -> int:
        return max(0, len(self.legs) - 1)
