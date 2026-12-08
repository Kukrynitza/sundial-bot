from __future__ import annotations

from datetime import date

from app.modules.transport.adapters.pass_rw import (
    extract_google_json,
    google_autocomplete_url,
    google_route_url,
    google_search_url,
)


def test_google_route_url() -> None:
    params = {
        "from": "Минск",
        "to": "Гомель",
        "from_exp": "2100000",
        "to_exp": "2100100",
        "date": "2026-12-09",
    }
    url = google_route_url(params)

    assert url.startswith("https://pass-rw-by.translate.goog/ru/route/?")
    assert "_x_tr_sl=ru" in url
    assert "_x_tr_tl=en" in url
    assert "2026-12-09" in url


def test_google_search_url_uses_seed_codes() -> None:
    url = google_search_url("Минск", "Гомель", date(2026, 12, 9))

    assert "https://pass-rw-by.translate.goog/ru/route/?" in url
    assert "from_exp=2100000" in url
    assert "to_exp=2100100" in url
    assert "date=2026-12-09" in url


def test_google_autocomplete_url() -> None:
    url = google_autocomplete_url("Минск")

    assert "/ru/ajax/autocomplete/search/?" in url
    assert "term=%D0%9C%D0%B8%D0%BD%D1%81%D0%BA" in url
    assert "_x_tr_tl=en" in url


def test_extract_google_json() -> None:
    sample = (
        '<html><body><script>var x=1;</script>'
        '[{"prefix":"г.","value":"Минск","exp":"2100000"}]'
        "</body></html>"
    )
    data = extract_google_json(sample)

    assert isinstance(data, list)
    assert data[0]["exp"] == "2100000"
