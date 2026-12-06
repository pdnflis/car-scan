import json
import sqlite3

from . import db, location, scoring


def build(conn: sqlite3.Connection) -> dict:
    distances = location.cached_distances(conn)
    cars = []
    for s in scoring.score_all(conn):
        hist = [dict(r) for r in conn.execute(
            "SELECT ts, price FROM price_history WHERE source=? AND source_id=? ORDER BY ts, rowid",
            (s["source"], s["source_id"]))]
        a = conn.execute("SELECT result, ts FROM analyses WHERE source=? AND source_id=?",
                         (s["source"], s["source_id"])).fetchone()
        cars.append({
            **{k: s[k] for k in ("source", "source_id", "url", "title", "price", "year",
                                 "mileage_km", "location", "first_seen", "last_seen")},
            "expected": round(s["expected"]) if s["expected"] else None,
            "discount_pct": round(s["discount_pct"], 1) if s["discount_pct"] is not None else None,
            "drop": s["drop"],
            "distance_km": location.distance_for(s["location"], distances),
            "history": hist,
            "analysis": json.loads(a["result"]) if a else None,
        })
    return {"generated": db.now(), "cars": cars}


def write(conn: sqlite3.Connection, path: str) -> int:
    location.populate_cache(conn)
    data = build(conn)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return len(data["cars"])
