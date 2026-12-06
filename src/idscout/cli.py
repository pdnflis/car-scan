import argparse
import json
import re
import time
from collections.abc import Callable
from contextlib import closing

from . import analysis, config, db, export, scoring
from .sources import blocket, riddermark, wayke

MODEL_RE = re.compile(r"\bid\.?\s?[45]\b", re.I)
SOURCE_RETRIES = 3


def fetch_source(name: str, fetch: Callable[[], list], attempts: int = SOURCE_RETRIES,
                 retry_delay: float = 2.0) -> list:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            listings = fetch()
            if listings:
                return listings
            last_error = RuntimeError("source returned no listings")
        except Exception as exc:
            last_error = exc
        if attempt < attempts:
            print(f"{name}: attempt {attempt} failed; retrying")
            time.sleep(attempt * retry_delay)
    raise last_error or RuntimeError(f"{name}: fetch failed")


def cmd_scan(args) -> None:
    with closing(db.connect(args.db)) as conn:
        _scan(conn, args)


def _scan(conn, args) -> None:
    def blocket_fetch() -> list:
        out = []
        for query in ("id.4", "id.5"):
            out += [l for l in blocket.fetch(query, args.max_price)
                    if MODEL_RE.search(l.title)
                    # Riddermark's own ads are covered, with richer data, by its adapter
                    and "riddermark" not in (l.location or "").lower()]
        return out

    sources = {
        "blocket": blocket_fetch,
        "riddermark": lambda: riddermark.fetch(args.max_price),
        "wayke": lambda: wayke.fetch(args.max_price),
    }
    for name, fetch in sources.items():
        started_at = db.now()
        # one failing source must not stop the others
        try:
            listings = fetch_source(name, fetch)
        except Exception as e:
            db.record_scan(conn, name, started_at, "failed", error=repr(e))
            print(f"{name}: failed ({e!r}), skipping")
            continue
        if not listings:
            db.record_scan(conn, name, started_at, "warning", error="no listings found")
            print(f"{name}: no listings found; keeping stored data (site markup may have changed)")
            continue
        candidates = [listing for listing in listings if db.is_candidate(listing, args.max_price)]
        if not candidates:
            db.record_scan(conn, name, started_at, "warning", len(listings), 0,
                           error="no qualifying candidates")
            print(f"{name}: no qualifying candidates; keeping prior active data")
            continue
        if db.suspicious_drop(conn, name, len(candidates)):
            previous = db.source_health(conn)
            expected = next((row["candidates_found"] for row in previous if row["source"] == name), "?")
            db.record_scan(conn, name, started_at, "warning", len(listings), len(candidates),
                           error=f"candidate count dropped sharply from {expected}")
            print(f"{name}: suspicious drop from {expected} to {len(candidates)} candidates; keeping prior active data")
            continue
        seen = {listing.source_id for listing in candidates}
        for listing in candidates:
            db.upsert(conn, listing, args.max_price)
        gone = db.mark_inactive(conn, name, seen)
        conn.commit()
        db.record_scan(conn, name, started_at, "ok", len(listings), len(seen), gone)
        print(f"{name}: {len(seen)} candidates from {len(listings)} listings, {gone} no longer active")


def cmd_analyze(args) -> None:
    with closing(db.connect(args.db)) as conn:
        count = len(scoring.score_all(conn)) if args.all else args.n
        n = analysis.analyze_top(conn, scoring.score_all(conn), count, args.model)
        print(f"analysed {n} listings")


def cmd_export(args) -> None:
    with closing(db.connect(args.db)) as conn:
        settings = config.load(args.config)
        print(f"exported {export.write(conn, args.out, settings, args.notify)} listings to {args.out}")


def cmd_top(args) -> None:
    with closing(db.connect(args.db)) as conn:
        _top(conn, args)


def _top(conn, args) -> None:
    for s in scoring.score_all(conn)[: args.n]:
        d = s["discount_pct"]
        disc = f"{d:+6.1f}%" if d is not None else "   n/a"
        print(f"{disc}  {s['price']:>8} kr  {s['year']}  {s['mileage_km'] / 10:>7.1f} mil  "
              f"drop {s['drop']:>6}  {s['title'][:40]}  {s['url']}")
        a = conn.execute("SELECT result FROM analyses WHERE source=? AND source_id=?",
                         (s["source"], s["source_id"])).fetchone()
        if a:
            r = json.loads(a["result"])
            print(f"    AI: {r.get('verdict')} ({r.get('score')}/10) {r.get('summary', '')}")
            for f in r.get("red_flags", []):
                print(f"      ! {f}")


def cmd_watch(args) -> None:
    with closing(db.connect(args.db)) as conn:
        db.set_watch_status(conn, args.car, args.status, args.note)
        print(f"{args.car}: {args.status}")


def main() -> None:
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config")
    pre_args, _ = pre.parse_known_args()
    defaults = config.load(pre_args.config)

    p = argparse.ArgumentParser(prog="idscout")
    p.add_argument("--db", default="data/idscout.db")
    p.add_argument("--config", help="path to an .idscout.toml file")
    sub = p.add_subparsers(required=True)
    s = sub.add_parser("scan")
    s.add_argument("--max-price", type=int, default=defaults["max_price"])
    s.set_defaults(func=cmd_scan)
    t = sub.add_parser("top")
    t.add_argument("-n", type=int, default=15)
    t.set_defaults(func=cmd_top)
    a = sub.add_parser("analyze")
    a.add_argument("-n", type=int, default=defaults["analysis_count"])
    a.add_argument("--model", default=analysis.DEFAULT_MODEL)
    a.add_argument("--all", action="store_true", help="analyze every active unique listing")
    a.set_defaults(func=cmd_analyze)
    e = sub.add_parser("export")
    e.add_argument("--out", default="docs/candidates.json")
    e.add_argument("--notify", action="store_true", help="send configured webhook notifications")
    e.set_defaults(func=cmd_export)
    w = sub.add_parser("watch")
    w.add_argument("car", help="car key, for example wayke/<id>")
    w.add_argument("status", choices=("new", "saved", "contacted", "test-drive", "rejected"))
    w.add_argument("--note", default="")
    w.set_defaults(func=cmd_watch)
    args = p.parse_args()
    args.func(args)
