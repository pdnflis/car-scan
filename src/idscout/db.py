import re
import sqlite3
from datetime import datetime, timezone

from .models import Listing

MAX_MILEAGE_KM = 80_000
SCHEMA_VERSION = 2
TOWBAR_RE = re.compile(r"(?:\bdrag(?:krok)?\b|\btow\s*bar\b|\btowbar\b|\bsläpvagnskrok\b)", re.I)
NO_TOWBAR_RE = re.compile(r"(?:\butan\s+drag|\bingen\s+dragkrok|\bno\s+tow(?:\s*bar|bar|hook))", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    version INTEGER NOT NULL
);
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
CREATE TABLE IF NOT EXISTS scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    status TEXT NOT NULL,
    listings_found INTEGER NOT NULL DEFAULT 0,
    candidates_found INTEGER NOT NULL DEFAULT 0,
    inactive_count INTEGER NOT NULL DEFAULT 0,
    error TEXT
);
CREATE TABLE IF NOT EXISTS watchlist (
    car_key TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('new','saved','contacted','test-drive','rejected')),
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_listings_active_price ON listings(active, price);
CREATE INDEX IF NOT EXISTS idx_listings_location ON listings(location);
CREATE INDEX IF NOT EXISTS idx_price_history_listing ON price_history(source, source_id, ts);
CREATE INDEX IF NOT EXISTS idx_scan_runs_source_finished ON scan_runs(source, finished_at);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def has_towbar(listing: Listing) -> bool:
    text = f"{listing.title or ''} {listing.description or ''}"
    return not NO_TOWBAR_RE.search(text) and bool(TOWBAR_RE.search(text))


def is_candidate(listing: Listing, max_price: int | None = None) -> bool:
    return (listing.mileage_km is not None
            and listing.mileage_km <= MAX_MILEAGE_KM
            and (max_price is None or listing.price is None or listing.price <= max_price)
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
    migrate(conn)
    purge_ineligible(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT version FROM schema_meta WHERE id=1").fetchone()
    version = row["version"] if row else 0
    if version < 1:
        # Existing databases are upgraded by the idempotent CREATE TABLE/INDEX schema above.
        version = 1
    if version < SCHEMA_VERSION:
        # Version 2 adds watchlist and indexes; all schema changes are additive for SQLite.
        version = SCHEMA_VERSION
    conn.execute("INSERT INTO schema_meta(id, version) VALUES(1, ?) "
                 "ON CONFLICT(id) DO UPDATE SET version=excluded.version", (version,))
    conn.commit()


def set_watch_status(conn: sqlite3.Connection, car_key: str, status: str, note: str = "") -> None:
    conn.execute(
        "INSERT INTO watchlist(car_key,status,note,updated_at) VALUES(?,?,?,?) "
        "ON CONFLICT(car_key) DO UPDATE SET status=excluded.status, note=excluded.note, "
        "updated_at=excluded.updated_at",
        (car_key, status, note, now()),
    )
    conn.commit()


def watch_statuses(conn: sqlite3.Connection) -> dict[str, dict]:
    return {row["car_key"]: dict(row) for row in conn.execute("SELECT * FROM watchlist")}


def upsert(conn: sqlite3.Connection, l: Listing, max_price: int | None = None) -> bool:
    if not is_candidate(l, max_price):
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


def record_scan(conn: sqlite3.Connection, source: str, started_at: str, status: str,
                listings_found: int = 0, candidates_found: int = 0,
                inactive_count: int = 0, error: str | None = None) -> None:
    conn.execute(
        "INSERT INTO scan_runs "
        "(source, started_at, finished_at, status, listings_found, candidates_found, inactive_count, error) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (source, started_at, now(), status, listings_found, candidates_found,
         inactive_count, error),
    )
    conn.commit()


def source_health(conn: sqlite3.Connection) -> list[dict]:
    latest = conn.execute(
        "SELECT r.* FROM scan_runs r WHERE r.id=("
        "SELECT r2.id FROM scan_runs r2 WHERE r2.source=r.source "
        "ORDER BY r2.finished_at DESC, r2.id DESC LIMIT 1) ORDER BY r.source"
    ).fetchall()
    return [dict(row) for row in latest]


def suspicious_drop(conn: sqlite3.Connection, source: str, candidates_found: int) -> bool:
    previous = conn.execute(
        "SELECT candidates_found FROM scan_runs WHERE source=? AND status='ok' "
        "ORDER BY finished_at DESC, id DESC LIMIT 1",
        (source,),
    ).fetchone()
    return bool(previous and previous["candidates_found"] >= 5
                and candidates_found * 2 < previous["candidates_found"])
