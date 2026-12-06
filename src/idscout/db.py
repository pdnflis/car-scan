import sqlite3
from datetime import datetime, timezone

from .models import Listing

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
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def upsert(conn: sqlite3.Connection, l: Listing) -> None:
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
