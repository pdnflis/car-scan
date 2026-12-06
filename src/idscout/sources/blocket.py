"""Best-effort Blocket adapter.

Blocket's markup changes; this reads the JSON embedded in the search page
(<script id="__NEXT_DATA__">) and walks it for ad-like objects. Verify against the live
site and check Blocket's terms before running on a schedule. Keep request volume low.
"""
import json
import time

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Listing

BASE = "https://www.blocket.se/annonser/hela_sverige/fordon/bilar"
HEADERS = {"User-Agent": "idscout/0.1 (personal car search)", "Accept-Language": "sv-SE"}


def _walk(node):
    if isinstance(node, dict):
        if "ad_id" in node or ("id" in node and "subject" in node):
            yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _int(v) -> int | None:
    if isinstance(v, dict):
        v = v.get("value")
    try:
        return int(str(v).replace(" ", "").split(".")[0])
    except (TypeError, ValueError):
        return None


def parse(html: str) -> list[Listing]:
    tag = HTMLParser(html).css_first("script#__NEXT_DATA__")
    if tag is None:
        return []
    data = json.loads(tag.text())
    seen, out = set(), []
    for ad in _walk(data):
        sid = str(ad.get("ad_id") or ad.get("id"))
        if sid in seen:
            continue
        seen.add(sid)
        out.append(Listing(
            source="blocket", source_id=sid,
            url=ad.get("share_url") or f"https://www.blocket.se/annons/{sid}",
            title=ad.get("subject") or ad.get("heading") or "",
            price=_int(ad.get("price")),
            year=_int(ad.get("year") or ad.get("regdate")),
            mileage_km=_int(ad.get("mileage")),
            location=(ad.get("location") or {}).get("name")
            if isinstance(ad.get("location"), dict) else None,
        ))
    return out


def fetch(query: str, max_price: int, pages: int = 3) -> list[Listing]:
    results: list[Listing] = []
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as c:
        for page in range(1, pages + 1):
            r = c.get(BASE, params={"q": query, "price_end": max_price, "page": page})
            r.raise_for_status()
            found = parse(r.text)
            if not found:
                break
            results.extend(found)
            time.sleep(2)
    return results
