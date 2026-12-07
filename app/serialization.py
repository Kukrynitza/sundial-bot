from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from .models import SeatOption, Trip


def trip_to_dict(trip: Trip) -> dict[str, Any]:
    return {
        "source": trip.source,
        "transport": trip.transport,
        "from_city": trip.from_city,
        "to_city": trip.to_city,
        "departure": trip.departure.isoformat(),
        "arrival": trip.arrival.isoformat(),
        "duration_seconds": trip.duration.total_seconds(),
        "carrier": trip.carrier,
        "options": [
            {
                "label": option.label,
                "seats": option.seats,
                "price": str(option.price) if option.price is not None else None,
                "currency": option.currency,
                "car_type": option.car_type,
            }
            for option in trip.options
        ],
        "buy_url": trip.buy_url,
        "trip_key": trip.trip_key,
        "trip_number": trip.trip_number,
    }


def trip_from_dict(data: dict[str, Any]) -> Trip:
    options = [
        SeatOption(
            label=str(item.get("label") or "Места"),
            seats=item.get("seats"),
            price=Decimal(item["price"]) if item.get("price") is not None else None,
            currency=item.get("currency"),
            car_type=item.get("car_type"),
        )
        for item in data.get("options", [])
    ]
    return Trip(
        source=data["source"],
        transport=data["transport"],
        from_city=data["from_city"],
        to_city=data["to_city"],
        departure=datetime.fromisoformat(data["departure"]),
        arrival=datetime.fromisoformat(data["arrival"]),
        duration=timedelta(seconds=float(data.get("duration_seconds") or 0)),
        carrier=data.get("carrier"),
        options=options,
        buy_url=data.get("buy_url", ""),
        trip_key=data["trip_key"],
        trip_number=data.get("trip_number"),
    )


def trip_label(trip: Trip) -> str:
    number = f" {trip.trip_number.strip()}" if trip.trip_number else ""
    return f"{trip.departure:%H:%M} → {trip.arrival:%H:%M}{number}"
