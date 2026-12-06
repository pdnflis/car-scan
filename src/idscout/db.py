import re
import sqlite3
from datetime import datetime, timezone

from .models import Listing

MAX_MILEAGE_KM = 80_000
TOWBAR_RE = re.compile(r"(?:\bdrag(?:krok)?\b|\btow\s*bar\b|\btowbar\b|\bsläpvagnskrok\b)", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    url TEXT, title TEXT, price INTEGER, year INTEGER, mileage_km INTEGER,
    location TEXT, description TEXT,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (source, source_id)
);
CREATE TABLE IF NOT EXISTS price_history (
    source TEXT NOT NULL, source_id TEXT NOT NULL,
    ts TEXT NOT NULL, price INTEGER
);
CREATE TABLE IF NOT EXISTS analyses (
    source TEXT NOT NULL, source_id TEXT NOT NULL,
    input_hash TEXT NOT NULL, ts TEXT NOT NULL, model TEXT, result TEXT NOT NULL,
    PRIMARY KEY (source, source_id)
);
CREATE TABLE IF NOT EXISTS location_cache (
    place TEXT PRIMARY KEY,
    latitude REAL,
    longitude REAL,
    display_name TEXT,
    updated_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def has_towbar(listing: Listing) -> bool:
    return bool(TOWBAR_RE.search(f"{listing.title or ''} {listing.description or ''}"))


def is_candidate(listing: Listing) -> bool:
    return (listing.mileage_km is not None
            and listing.mileage_km <= MAX_MILEAGE_KM
            and has_towbar(listing))


def purge_ineligible(conn: sqlite3.Connection) -> int:
    rows = conn.execute("SELECT * FROM listings").fetchall()
    removed = 0
    for row in rows:
        listing = Listing(
            source=row["source"], source_id=row["source_id"], url=row["url"] or "",
            title=row["title"] or "", price=row["price"], year=row["year"],
            mileage_km=row["mileage_km"], location=row["location"],
            description=row["description"],
        )
        if is_candidate(listing):
            continue
        conn.execute("DELETE FROM listings WHERE source=? AND source_id=?",
                     (listing.source, listing.source_id))
        conn.execute("DELETE FROM price_history WHERE source=? AND source_id=?",
                     (listing.source, listing.source_id))
        conn.execute("DELETE FROM analyses WHERE source=? AND source_id=?",
                     (listing.source, listing.source_id))
        removed += 1
    if removed:
        conn.commit()
    return removed


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    purge_ineligible(conn)
    return conn


def upsert(conn: sqlite3.Connection, l: Listing) -> bool:
    if not is_candidate(l):
        conn.execute("DELETE FROM listings WHERE source=? AND source_id=?", (l.source, l.source_id))
        conn.execute("DELETE FROM price_history WHERE source=? AND source_id=?", (l.source, l.source_id))
        conn.execute("DELETE FROM analyses WHERE source=? AND source_id=?", (l.source, l.source_id))
        return False
    ts = now()
    row = conn.execute(
        "SELECT price FROM listings WHERE source=? AND source_id=?",
        (l.source, l.source_id),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO listings (source, source_id, url, title, price, year, mileage_km,"
            " location, description, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (l.source, l.source_id, l.url, l.title, l.price, l.year, l.mileage_km,
             l.location, l.description, ts, ts),
        )
    else:
        conn.execute(
            "UPDATE listings SET url=?, title=?, price=?, year=?, mileage_km=?, location=?,"
            " description=COALESCE(?, description), last_seen=?, active=1"
            " WHERE source=? AND source_id=?",
            (l.url, l.title, l.price, l.year, l.mileage_km, l.location, l.description,
             ts, l.source, l.source_id),
        )
    if row is None or row["price"] != l.price:
        conn.execute(
            "INSERT INTO price_history (source, source_id, ts, price) VALUES (?,?,?,?)",
            (l.source, l.source_id, ts, l.price),
        )
    return True


def mark_inactive(conn: sqlite3.Connection, source: str, seen_ids: set[str]) -> int:
    rows = conn.execute(
        "SELECT source_id FROM listings WHERE source=? AND active=1", (source,)
    ).fetchall()
    gone = [r["source_id"] for r in rows if r["source_id"] not in seen_ids]
    for sid in gone:
        conn.execute(
            "UPDATE listings SET active=0 WHERE source=? AND source_id=?", (source, sid)
        )
    return len(gone)
