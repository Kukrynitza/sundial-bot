from __future__ import annotations

from datetime import date

from app.modules.transport.adapters.atlasbus import search_url as atlas_search_url
from app.modules.transport.adapters.pass_rw import (
    fallback_url as bzd_fallback_url,
    public_search_url,
)


def test_atlas_search_url() -> None:
    url = atlas_search_url("Минск", "Витебск", date(2026, 12, 8))
    assert "https://atlasbus.by/" in url
    assert "2026-12-08" in url
    assert "%D0%9C" in url


def test_bzd_fallback_url() -> None:
    url = bzd_fallback_url("Минск", "Гомель", date(2026, 12, 8))
    assert "https://pass.rw.by/ru/route/?" in url
    assert "from_exp=2100000" in url
    assert "to_exp=2100100" in url
    assert "date=2026-12-08" in url


def test_public_bzd_url_direct() -> None:
    url = public_search_url("Минск", "Гомель", date(2026, 12, 8))
    assert url.startswith("https://pass.rw.by/ru/route/?")


def test_public_bzd_url_via_google() -> None:
    url = public_search_url("Минск", "Гомель", date(2026, 12, 8), via_google=True)
    assert url.startswith("https://pass-rw-by.translate.goog/ru/route/?")
