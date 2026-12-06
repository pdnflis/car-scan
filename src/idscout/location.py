"""Location geocoding and straight-line distances from Malmö.

Coordinates are cached in SQLite. Distances are presentation metadata only and are
intentionally excluded from market fitting, ranking and candidate filtering.
"""
import math
import re
import sqlite3
import time
from collections.abc import Callable

import httpx

from . import db

MALMO = (55.6050, 13.0038)
GEOCODE_URL = "https://nominatim.openstreetmap.org/search"
HEADERS = {
    "User-Agent": "idscout/0.1 (Swedish used-car listing location display)",
    "Accept-Language": "sv-SE,sv;q=0.9",
}
RETRY_DAYS = 30


def normalize(value: str | None) -> str | None:
    """Extract a place suitable for geocoding from a listing location."""
    if not value:
        return None
    place = re.split(r"\s+[∙•]\s+", value, maxsplit=1)[0]
    place = re.sub(r"\s*\((?:Företag|Privat)\)\s*$", "", place, flags=re.I)
    return place.strip() or None


def haversine_km(lat1: float, lon1: float, lat2: float = MALMO[0],
                 lon2: float = MALMO[1]) -> float:
    """Return the great-circle distance in kilometres."""
    radius_km = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def geocode(place: str, client: httpx.Client) -> tuple[float, float, str | None] | None:
    response = client.get(
        GEOCODE_URL,
        params={
            "q": place,
            "format": "jsonv2",
            "limit": 1,
            "countrycodes": "se",
        },
    )
    response.raise_for_status()
    data = response.json()
    if not data:
        return None
    return float(data[0]["lat"]), float(data[0]["lon"]), data[0].get("display_name")


def populate_cache(
    conn: sqlite3.Connection,
    geocoder: Callable[[str, httpx.Client], tuple[float, float, str | None] | None] = geocode,
    delay: float = 1.05,
    max_requests: int = 150,
) -> int:
    """Geocode missing active-listing locations, respecting Nominatim's request rate."""
    places = {
        place
        for row in conn.execute("SELECT DISTINCT location FROM listings WHERE active=1")
        if (place := normalize(row["location"]))
    }
    existing = {
        row["place"]: row
        for row in conn.execute(
            "SELECT * FROM location_cache "
            "WHERE latitude IS NOT NULL OR updated_at >= datetime('now', ?) ",
            (f"-{RETRY_DAYS} days",),
        )
    }
    pending = sorted(places - existing.keys())[:max_requests]
    resolved = 0
    with httpx.Client(headers=HEADERS, timeout=20) as client:
        for index, place in enumerate(pending):
            try:
                result = geocoder(place, client)
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                print(f"location: failed to geocode {place!r} ({exc!r}), keeping unknown")
                result = None
            latitude, longitude, display_name = result or (None, None, None)
            conn.execute(
                "INSERT INTO location_cache "
                "(place, latitude, longitude, display_name, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(place) DO UPDATE SET latitude=excluded.latitude, "
                "longitude=excluded.longitude, display_name=excluded.display_name, "
                "updated_at=excluded.updated_at",
                (place, latitude, longitude, display_name, db.now()),
            )
            conn.commit()
            resolved += result is not None
            if delay and index + 1 < len(pending):
                time.sleep(delay)
    return resolved


def cached_distances(conn: sqlite3.Connection, home: tuple[float, float] = MALMO) -> dict[str, float]:
    """Map normalized places to distance from the configured home coordinates."""
    return {
        row["place"]: round(haversine_km(row["latitude"], row["longitude"], *home), 1)
        for row in conn.execute(
            "SELECT place, latitude, longitude FROM location_cache "
            "WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
        )
    }


def distance_for(value: str | None, distances: dict[str, float]) -> float | None:
    return distances.get(place) if (place := normalize(value)) else None
