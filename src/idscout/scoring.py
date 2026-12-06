"""Duplicate-aware relative value estimation and price-history metrics."""
import sqlite3
from datetime import datetime, timezone

from . import vehicles


def _solve(A: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        if abs(M[i][i]) < 1e-9:
            raise ValueError("singular")
        for r in range(n):
            if r != i:
                f = M[r][i] / M[i][i]
                M[r] = [x - f * y for x, y in zip(M[r], M[i])]
    return [M[i][n] / M[i][i] for i in range(n)]


def fit(rows: list[tuple[int, int, int]]) -> list[float] | None:
    """Backward-compatible simple year/mileage fit used by focused tests."""
    if len(rows) < 6:
        return None
    X = [[1.0, y - 2020, m / 1000] for y, m, _ in rows]
    return _fit_matrix(X, [float(p) for *_, p in rows], min_rows=6)


def _fit_matrix(X: list[list[float]], targets: list[float], ridge: float = 2.0,
                min_rows: int = 8) -> list[float] | None:
    if len(X) < max(min_rows, len(X[0]) + 2):
        return None
    width = len(X[0])
    XtX = [[sum(r[i] * r[j] for r in X) for j in range(width)] for i in range(width)]
    Xty = [sum(r[i] * value for r, value in zip(X, targets)) for i in range(width)]
    # Ridge only categorical/continuous coefficients; leave the intercept unrestricted.
    for i in range(1, width):
        XtX[i][i] += ridge
    try:
        return _solve(XtX, Xty)
    except ValueError:
        return None


def _feature_vector(row: dict) -> list[float]:
    attrs = vehicles.attributes(row)
    return [
        1.0,
        row["year"] - 2020,
        row["mileage_km"] / 1000,
        float(attrs["model_family"] == "ID.5"),
        float(attrs["trim"] == "GTX"),
        float(attrs["trim"] == "Pure"),
        float(attrs["battery_kwh"] == 77),
        float(attrs["has_all_wheel_drive"] is True),
    ]


def _representative(group: list[dict]) -> dict:
    # Prefer the lowest current asking price, while taking richer identity/location from the
    # best source when the physical vehicle is advertised more than once.
    representative = min(group, key=lambda row: (row["price"], row["source"])).copy()
    priority = sorted(group, key=lambda row: {"riddermark": 3, "wayke": 2, "blocket": 1}.get(row["source"], 0), reverse=True)
    for field in ("title", "location", "description", "url"):
        representative[field] = next((row.get(field) for row in priority if row.get(field)), representative.get(field))
    representative["sources"] = sorted({row["source"] for row in group})
    representative["listing_urls"] = list(dict.fromkeys(row["url"] for row in priority if row.get("url")))
    representative["source_records"] = [
        {"source": row["source"], "source_id": row["source_id"], "url": row["url"]}
        for row in priority
    ]
    merged_attributes = {}
    for name in ("model_family", "trim", "battery_kwh", "has_heat_pump",
                 "has_all_wheel_drive", "vin", "registration"):
        merged_attributes[name] = next((vehicles.attributes(row)[name] for row in priority
                                        if vehicles.attributes(row)[name] is not None), None)
    representative.update(merged_attributes)
    return representative


def _combined_history(conn: sqlite3.Connection, group: list[dict]) -> list[dict]:
    history = []
    for row in group:
        history.extend(dict(item) for item in conn.execute(
            "SELECT ts, price FROM price_history WHERE source=? AND source_id=? ORDER BY ts, rowid",
            (row["source"], row["source_id"]),
        ))
    return sorted(history, key=lambda item: item["ts"])


def _price_metrics(history: list[dict], current: int) -> dict:
    if not history:
        history = [{"ts": datetime.now(timezone.utc).isoformat(), "price": current}]
    valid = [item for item in history if item.get("price") is not None]
    first = valid[0]["price"]
    first_seen = datetime.fromisoformat(valid[0]["ts"])
    changes = [item for index, item in enumerate(valid) if index and item["price"] != valid[index - 1]["price"]]
    drop = (first or 0) - current
    return {
        "drop": drop,
        "drop_pct": round(drop / first * 100, 1) if first else 0.0,
        "days_listed": max(0, (datetime.now(timezone.utc) - (first_seen.replace(tzinfo=timezone.utc) if first_seen.tzinfo is None else first_seen)).days),
        "price_changes": len(changes),
        "last_price_change": changes[-1]["ts"] if changes else None,
        "first_price": first,
    }


def score_all(conn: sqlite3.Connection) -> list[dict]:
    rows = [dict(row) for row in conn.execute(
        "SELECT * FROM listings WHERE active=1 AND price IS NOT NULL"
        " AND year IS NOT NULL AND mileage_km IS NOT NULL"
    )]
    groups = vehicles.group_duplicates(rows)
    representatives = [_representative(group) for group in groups]
    X = [_feature_vector(row) for row in representatives]
    coef = _fit_matrix(X, [float(row["price"]) for row in representatives]) if X else None
    simple_model = len(representatives) < 30
    if simple_model and representatives:
        simple_coef = fit([(row["year"], row["mileage_km"], row["price"]) for row in representatives])
        coef = None if simple_coef is None else [*simple_coef, *([0.0] * (len(X[0]) - len(simple_coef)))]
    sample_size = len(representatives)
    out = []
    for group, row in zip(groups, representatives):
        expected = None
        discount = None
        if coef:
            expected = sum(weight * value for weight, value in zip(coef, _feature_vector(row)))
            discount = (expected - row["price"]) / expected * 100 if expected > 0 else None
        history = _combined_history(conn, group)
        metrics = _price_metrics(history, row["price"])
        out.append({
            **row,
            "expected": expected,
            "discount_pct": discount,
            "market_sample_size": sample_size,
            "history": history,
            **metrics,
        })
    out.sort(key=lambda item: item["discount_pct"] if item["discount_pct"] is not None else -1e9,
             reverse=True)
    return out
