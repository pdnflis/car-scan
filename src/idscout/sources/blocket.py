"""Blocket Mobility (cars) adapter.

Reads the server-rendered search result cards at /mobility/search/car. Each card holds the
title, description, "YEAR ∙ N mil ∙ fuel ∙ range", price, seller/location and the ad link.
Mileage is shown in Swedish mil (10 km). Leasing ads (kr/månad) have no purchase price
and are skipped. Check Blocket's terms and keep request volume low.
"""
import re
import time

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Listing

BASE = "https://www.blocket.se/mobility/search/car"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept-Language": "sv-SE",
}
CARD = "article.mobility-search-ad-card"
ITEM_RE = re.compile(r"/mobility/item/(\d+)")
META_RE = re.compile(r"^(\d{4})\s*∙\s*(?:([\d\s]+)\s*mil\s*∙)?")
SPACES = re.compile(r"[\s\u00a0\u202f]+")


def _digits(text: str) -> int | None:
    d = re.sub(r"\D", "", text)
    return int(d) if d else None


def parse_card(card) -> Listing | None:
    link = next((a.attributes.get("href") for a in card.css("a")
                 if ITEM_RE.search(a.attributes.get("href") or "")), None)
    if not link:
        return None
    sid = ITEM_RE.search(link).group(1)
    title_node = card.css_first("h2")
    title = title_node.text(strip=True) if title_node else ""
    tokens = [SPACES.sub(" ", t).strip() for t in card.text(separator="|").split("|")]
    tokens = [t for t in tokens if t]

    meta_idx = next((i for i, t in enumerate(tokens) if META_RE.match(t)), None)
    if meta_idx is None:
        return None
    m = META_RE.match(tokens[meta_idx])
    year = int(m.group(1))
    mil = _digits(m.group(2)) if m.group(2) else None
    km = mil * 10 if mil else None
    # price follows the meta line and is followed by a bare "kr" (leasing shows "kr/månad")
    if meta_idx + 2 >= len(tokens) or tokens[meta_idx + 2] != "kr":
        return None
    price = _digits(tokens[meta_idx + 1])
    if price is None:
        return None

    description = None
    if title in tokens:
        j = tokens.index(title)
        if j + 1 < meta_idx:
            description = tokens[j + 1]
    location = seller = None
    for i, t in enumerate(tokens):
        if t in ("Företag", "Privat") and i > 0:
            location, seller = tokens[i - 1], t
            break
    return Listing(
        source="blocket", source_id=sid, url=f"https://www.blocket.se/mobility/item/{sid}",
        title=title, price=price, year=year, mileage_km=km,
        location=f"{location} ({seller})" if location and seller else location,
        description=description,
    )


def parse(html: str) -> list[Listing]:
    return [l for l in (parse_card(c) for c in HTMLParser(html).css(CARD)) if l]


def fetch(query: str, max_price: int, pages: int = 4, delay: float = 2.0) -> list[Listing]:
    results: dict[str, Listing] = {}
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as c:
        for page in range(1, pages + 1):
            r = c.get(BASE, params={"q": query, "price_to": max_price, "page": page})
            r.raise_for_status()
            new = {l.source_id: l for l in parse(r.text) if l.source_id not in results}
            results.update(new)
            if not new:
                break
            time.sleep(delay)
    return list(results.values())
