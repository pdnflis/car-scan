"""LLM analysis of shortlisted cars via GitHub Models (needs GITHUB_TOKEN with models:read)."""
import hashlib
import json
import os
import sqlite3

import httpx

from . import db

URL = "https://models.github.ai/inference/chat/completions"
DEFAULT_MODEL = "openai/gpt-4.1"

SYSTEM = """You are an expert used-car advisor for the Swedish market, specialising in VW ID.4/ID.5.
The buyer wants the best value for money (budget 350 000 SEK). Judge ONLY from the data given;
say "unknown" instead of guessing. Consider: battery size (52/77 kWh), trim (Pure, Pro, Pro
Performance, GTX), remaining 8 yr/160 000 km battery warranty, software/charging-speed variant,
heat pump, towing hook, import vs Swedish delivery, accident/service hints, price vs the market
estimate and price drops.
Reply with JSON only: {"verdict": "buy"|"consider"|"skip", "score": 0-10, "summary": str,
"red_flags": [str], "positives": [str], "questions_for_seller": [str], "suggested_offer_sek": int|null}"""


def input_hash(row: dict) -> str:
    keys = ("title", "price", "year", "mileage_km", "description")
    return hashlib.sha256(json.dumps([row.get(k) for k in keys]).encode()).hexdigest()[:16]


def build_prompt(row: dict, history: list[dict]) -> str:
    facts = {k: row.get(k) for k in
             ("title", "price", "year", "mileage_km", "location", "description", "url",
              "first_seen")}
    facts["market_expected_price"] = round(row["expected"]) if row.get("expected") else None
    facts["discount_vs_market_pct"] = (
        round(row["discount_pct"], 1) if row.get("discount_pct") is not None else None)
    facts["price_history"] = history
    return json.dumps(facts, ensure_ascii=False)


def call_model(prompt: str, model: str = DEFAULT_MODEL) -> dict:
    token = os.environ["GITHUB_TOKEN"]
    r = httpx.post(
        URL,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"},
        json={"model": model, "temperature": 0.2,
              "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": SYSTEM},
                           {"role": "user", "content": prompt}]},
        timeout=90,
    )
    r.raise_for_status()
    try:
        content = r.json()["choices"][0]["message"]["content"] or ""
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"unexpected API response: {r.text[:300]!r}") from e
    return parse_json_reply(content)


def parse_json_reply(content: str) -> dict:
    """Models sometimes wrap JSON in markdown fences or add prose; take the outer object."""
    start, end = content.find("{"), content.rfind("}")
    if start == -1 or end <= start:
        raise ValueError(f"no JSON object in model reply: {content[:300]!r}")
    return json.loads(content[start:end + 1])


def analyze_top(conn: sqlite3.Connection, scored: list[dict], n: int,
                model: str = DEFAULT_MODEL, llm=None) -> int:
    done = 0
    for row in scored[:n]:
        h = input_hash(row)
        existing = conn.execute(
            "SELECT input_hash FROM analyses WHERE source=? AND source_id=?",
            (row["source"], row["source_id"]),
        ).fetchone()
        if existing and existing["input_hash"] == h:
            continue
        hist = [dict(r) for r in conn.execute(
            "SELECT ts, price FROM price_history WHERE source=? AND source_id=? ORDER BY ts, rowid",
            (row["source"], row["source_id"]))]
        try:
            result = (llm or call_model)(build_prompt(row, hist), model)
        except Exception as e:
            print(f"analysis failed for {row['source']}/{row['source_id']}: {e!r}")
            continue
        conn.execute(
            "INSERT OR REPLACE INTO analyses (source, source_id, input_hash, ts, model, result)"
            " VALUES (?,?,?,?,?,?)",
            (row["source"], row["source_id"], h, db.now(), model,
             json.dumps(result, ensure_ascii=False)),
        )
        conn.commit()
        done += 1
    return done
