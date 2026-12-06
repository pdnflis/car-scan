import argparse
import json
import re

from . import analysis, db, export, scoring
from .sources import blocket, riddermark, wayke

MODEL_RE = re.compile(r"\bid\.?\s?[45]\b", re.I)


def cmd_scan(args) -> None:
    conn = db.connect(args.db)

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
        # one failing source must not stop the others
        try:
            listings = fetch()
        except Exception as e:
            print(f"{name}: failed ({e!r}), skipping")
            continue
        if not listings:
            print(f"{name}: no listings found; keeping stored data (site markup may have changed)")
            continue
        candidates = [listing for listing in listings if db.is_candidate(listing)]
        seen = {listing.source_id for listing in candidates}
        for listing in candidates:
            db.upsert(conn, listing)
        gone = db.mark_inactive(conn, name, seen)
        conn.commit()
        print(f"{name}: {len(seen)} candidates from {len(listings)} listings, {gone} no longer active")


def cmd_analyze(args) -> None:
    conn = db.connect(args.db)
    n = analysis.analyze_top(conn, scoring.score_all(conn), args.n, args.model)
    print(f"analysed {n} listings")


def cmd_export(args) -> None:
    conn = db.connect(args.db)
    print(f"exported {export.write(conn, args.out)} listings to {args.out}")


def cmd_top(args) -> None:
    conn = db.connect(args.db)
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


def main() -> None:
    p = argparse.ArgumentParser(prog="idscout")
    p.add_argument("--db", default="data/idscout.db")
    sub = p.add_subparsers(required=True)
    s = sub.add_parser("scan")
    s.add_argument("--max-price", type=int, default=400_000)
    s.set_defaults(func=cmd_scan)
    t = sub.add_parser("top")
    t.add_argument("-n", type=int, default=15)
    t.set_defaults(func=cmd_top)
    a = sub.add_parser("analyze")
    a.add_argument("-n", type=int, default=10)
    a.add_argument("--model", default=analysis.DEFAULT_MODEL)
    a.set_defaults(func=cmd_analyze)
    e = sub.add_parser("export")
    e.add_argument("--out", default="docs/candidates.json")
    e.set_defaults(func=cmd_export)
    args = p.parse_args()
    args.func(args)
