"""Opt-in live smoke tests. Run with IDSCOUT_LIVE_TESTS=1 pytest -m integration."""
import os

import httpx
import pytest

from idscout import location
from idscout.sources import blocket, riddermark, wayke

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def require_live_tests():
    if os.environ.get("IDSCOUT_LIVE_TESTS") != "1":
        pytest.skip("set IDSCOUT_LIVE_TESTS=1 to contact live services")


def test_wayke_live_parser_smoke():
    listings = wayke.fetch(500_000, pages=1, delay=0)
    assert listings
    assert all(item.url.startswith("https://www.wayke.se/objekt/") for item in listings)


def test_blocket_live_parser_smoke():
    listings = blocket.fetch("id.4", 500_000, pages=1, delay=0)
    assert listings
    assert all(item.source == "blocket" for item in listings)


def test_riddermark_live_parser_smoke():
    listings = riddermark.fetch(500_000)
    assert listings
    assert all(item.price is not None for item in listings)


def test_nominatim_live_smoke():
    with httpx.Client(headers=location.HEADERS, timeout=20) as client:
        result = location.geocode("Malmö", client)
    assert result is not None
