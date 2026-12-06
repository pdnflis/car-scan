"""Optional webhook notifications for newly seen listings and price drops."""
import json
import os
from pathlib import Path

import httpx


def _load_previous(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {f"{car['source']}/{car['source_id']}": car for car in data.get("cars", [])}


def send_if_configured(previous: Path, current: dict) -> int:
    """Send a generic JSON webhook payload and return the number of reported events."""
    webhook = os.environ.get("IDSCOUT_WEBHOOK_URL")
    if not webhook:
        return 0
    before = _load_previous(previous)
    events: list[str] = []
    for car in current["cars"]:
        identity = f"{car['source']}/{car['source_id']}"
        old = before.get(identity)
        if old is None:
            events.append(f"New: {car['title']} — {car['price']:,} SEK")
        elif old.get("price") and car.get("price") and car["price"] < old["price"]:
            events.append(
                f"Price drop: {car['title']} — {old['price']:,} → {car['price']:,} SEK"
            )
    if not events:
        return 0
    payload = {
        "title": f"idscout: {len(events)} listing update(s)",
        "text": "\n".join(events[:50]),
        "events": events,
    }
    response = httpx.post(webhook, json=payload, timeout=20)
    response.raise_for_status()
    return len(events)
