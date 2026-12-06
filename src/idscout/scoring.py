"""Value score: how much cheaper a car is than the price expected for its year/mileage.

Expected price is a least-squares fit price ~ a + b*year + c*mileage over active listings.
Positive discount_pct means cheaper than the market fit.
"""
import sqlite3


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
    """rows: (year, mileage_km, price). Returns [a, b_year, c_mileage_per_1000km]."""
    if len(rows) < 6:
        return None
    X = [[1.0, y - 2020, m / 1000] for y, m, _ in rows]
    t = [float(p) for *_, p in rows]
    XtX = [[sum(r[i] * r[j] for r in X) for j in range(3)] for i in range(3)]
    Xty = [sum(r[i] * v for r, v in zip(X, t)) for i in range(3)]
    try:
        return _solve(XtX, Xty)
    except ValueError:
        return None


def score_all(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM listings WHERE active=1 AND price IS NOT NULL"
        " AND year IS NOT NULL AND mileage_km IS NOT NULL"
    ).fetchall()
    coef = fit([(r["year"], r["mileage_km"], r["price"]) for r in rows])
    out = []
    for r in rows:
        expected = None
        discount = None
        if coef:
            expected = coef[0] + coef[1] * (r["year"] - 2020) + coef[2] * r["mileage_km"] / 1000
            discount = (expected - r["price"]) / expected * 100 if expected > 0 else None
        hist = conn.execute(
            "SELECT price FROM price_history WHERE source=? AND source_id=? ORDER BY ts, rowid",
            (r["source"], r["source_id"]),
        ).fetchall()
        first = hist[0]["price"] if hist else r["price"]
        out.append({**dict(r), "expected": expected, "discount_pct": discount,
                    "drop": (first or 0) - r["price"]})
    out.sort(key=lambda d: d["discount_pct"] if d["discount_pct"] is not None else -1e9,
             reverse=True)
    return out
