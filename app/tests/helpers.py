from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from app.modules.transport.models import SeatOption, Trip


def make_trip(
    index: int = 0,
    *,
    seats: int = 0,
    transport: str = "bus",
    source: str = "atlasbus",
    hour: int = 9,
) -> Trip:
    departure = datetime(2026, 12, 8, hour, 0)
    arrival = departure + timedelta(hours=4)
    return Trip(
        source=source,  # type: ignore[arg-type]
        transport=transport,  # type: ignore[arg-type]
        from_city="Минск",
        to_city="Гомель",
        departure=departure,
        arrival=arrival,
        duration=arrival - departure,
        carrier="Тест",
        options=[
            SeatOption(
                label="Плацкарт" if transport == "train" else "Автобус",
                seats=seats,
                price=Decimal("35"),
                currency="BYN",
            )
        ],
        buy_url="https://example.com",
        trip_key=f"k{index}",
        trip_number=f"T{index}",
    )
