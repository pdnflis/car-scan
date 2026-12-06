import json
import sqlite3
from pathlib import Path

from . import config, db, location, notifications, scoring


def build(conn: sqlite3.Connection, settings: dict | None = None) -> dict:
    settings = settings or config.load()
    distances = location.cached_distances(
        conn, (float(settings["home_latitude"]), float(settings["home_longitude"]))
    )
    watches = db.watch_statuses(conn)
    cars = []
    for s in scoring.score_all(conn):
        a = conn.execute("SELECT result, ts FROM analyses WHERE source=? AND source_id=?",
                         (s["source"], s["source_id"])).fetchone()
        cars.append({
            **{k: s[k] for k in ("source", "source_id", "url", "title", "price", "year",
                                 "mileage_km", "location", "first_seen", "last_seen")},
            "sources": s["sources"],
            "listing_urls": s["listing_urls"],
            "source_records": s["source_records"],
            "model_family": s["model_family"],
            "trim": s["trim"],
            "battery_kwh": s["battery_kwh"],
            "has_heat_pump": s["has_heat_pump"],
            "has_all_wheel_drive": s["has_all_wheel_drive"],
            "vin": s["vin"],
            "registration": s["registration"],
            "watch": watches.get(f"{s['source']}/{s['source_id']}"),
            "expected": round(s["expected"]) if s["expected"] else None,
            "discount_pct": round(s["discount_pct"], 1) if s["discount_pct"] is not None else None,
            "market_sample_size": s["market_sample_size"],
            "drop": s["drop"],
            "drop_pct": s["drop_pct"],
            "days_listed": s["days_listed"],
            "price_changes": s["price_changes"],
            "last_price_change": s["last_price_change"],
            "first_price": s["first_price"],
            "distance_km": location.distance_for(s["location"], distances),
            "history": s["history"],
            "analysis": json.loads(a["result"]) if a else None,
        })
    return {"generated": db.now(), "home_name": settings["home_name"],
            "source_health": db.source_health(conn), "cars": cars}


def write(conn: sqlite3.Connection, path: str, settings: dict | None = None,
          notify: bool = False) -> int:
    settings = settings or config.load()
    location.populate_cache(conn, max_requests=int(settings["geocode_max_requests"]))
    data = build(conn, settings)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    if notify:
        try:
            sent = notifications.send_if_configured(output, data)
            print(f"sent {sent} listing notifications")
        except Exception as exc:
            print(f"notification failed ({exc!r}); dashboard export continues")
    with output.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return len(data["cars"])
