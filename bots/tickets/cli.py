from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import date

import dateparser

from .formatting import format_result_plain
from .search import search_all


def parse_date(value: str) -> date:
    parsed = dateparser.parse(
        value,
        languages=["ru"],
        settings={
            "PREFER_DATES_FROM": "future",
            "DATE_ORDER": "DMY",
        },
    )
    if parsed is None:
        raise argparse.ArgumentTypeError(f"Не понял дату: {value!r}")
    return parsed.date()


async def _run(from_city: str, to_city: str, on_date: date) -> int:
    result = await search_all(from_city, to_city, on_date)
    print(format_result_plain(result, from_city, to_city, on_date))
    return 0 if result.trips else 1


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="python -m bots.tickets.cli",
        description="Поиск билетов на поезд и автобус",
    )
    parser.add_argument("from_city", help="Откуда, например Минск")
    parser.add_argument("to_city", help="Куда, например Гомель")
    parser.add_argument(
        "date",
        nargs="?",
        default="today",
        help="Дата: 20.12, 2026-12-09, завтра, today",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    on_date = parse_date(args.date)
    raise SystemExit(asyncio.run(_run(args.from_city, args.to_city, on_date)))


if __name__ == "__main__":
    main()
