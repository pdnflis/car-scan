"""Best-effort Riddermark Bil adapter (dealer stock, ID.4 / ID.5).

Written without access to the live site. Stock pages are assumed to live at
/bilar/volkswagen/<regnr>/ (sold cars move to /salda-bilar/). The adapter collects such
links from the stock list, then reads each detail page via JSON-LD, falling back to
title/meta text. Verify against the live site and adjust LIST_URLS if needed.
"""
import json
import re
import time

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Listing

ROOT = "https://www.riddermarkbil.se"
LIST_URLS = [f"{ROOT}/bilar/volkswagen/"]
HEADERS = {"User-Agent": "idscout/0.1 (personal car search)", "Accept-Language": "sv-SE"}
LINK_RE = re.compile(r'href="((?:https://www\.riddermarkbil\.se)?/bilar/volkswagen/([a-z0-9]{5,7})/?)"', re.I)
MODEL_RE = re.compile(r"\bid\.?\s?[45]\b", re.I)


def _num(text: str | None) -> int | None:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def find_links(html: str) -> dict[str, str]:
    """regnr -> absolute url"""
    out = {}
    for href, regnr in LINK_RE.findall(html):
        out[regnr.upper()] = href if href.startswith("http") else ROOT + href
    return out


def _jsonld(tree) -> list[dict]:
    items = []
    for s in tree.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(s.text())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, dict):
                items.append(d)
                stack.extend(v for v in d.values() if isinstance(v, (dict, list)))
            elif isinstance(d, list):
                stack.extend(d)
    return items


def parse_detail(html: str, url: str, regnr: str) -> Listing | None:
    tree = HTMLParser(html)
    title_node = tree.css_first("h1") or tree.css_first("title")
    title = title_node.text(strip=True) if title_node else ""
    price = year = km = None
    description = None
    for d in _jsonld(tree):
        offers = d.get("offers")
        if isinstance(offers, list):
            offers = offers[0] if offers else None
        if isinstance(offers, dict) and price is None:
            price = _num(str(offers.get("price", "")))
        if year is None:
            year = _num(str(d.get("vehicleModelDate") or d.get("productionDate") or "")[:4])
        mil = d.get("mileageFromOdometer")
        if km is None and mil:
            val = mil.get("value") if isinstance(mil, dict) else mil
            km = _num(str(val))
            # schema.org mileage is sometimes in Swedish mil (10 km)
            if isinstance(mil, dict) and str(mil.get("unitCode", "")).upper() == "SMI":
                km = km * 10 if km else km
        description = description or d.get("description")
    text = tree.body.text(separator=" ") if tree.body else html
    if price is None:
        m = re.search(r"(\d[\d\s\u00a0]{3,9})\s*kr\b", text)
        price = _num(m.group(1)) if m else None
    if km is None:
        m = re.search(r"(\d[\d\s\u00a0]{0,8})\s*(km|mil)\b", text, re.I)
        if m:
            km = _num(m.group(1))
            if m.group(2).lower() == "mil" and km:
                km *= 10
    if year is None:
        m = re.search(r"\b(20[12]\d)\b", title) or re.search(r"\b(20[12]\d)\b", text)
        year = int(m.group(1)) if m else None
    if not MODEL_RE.search(title or text[:500]):
        return None
    return Listing(
        source="riddermark", source_id=regnr, url=url, title=title, price=price,
        year=year, mileage_km=km, description=description,
    )


def fetch(max_price: int, delay: float = 2.0) -> list[Listing]:
    results: list[Listing] = []
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as c:
        links: dict[str, str] = {}
        for u in LIST_URLS:
            r = c.get(u)
            r.raise_for_status()
            links.update(find_links(r.text))
        for regnr, url in links.items():
            time.sleep(delay)
            r = c.get(url)
            if r.status_code != 200:
                continue
            l = parse_detail(r.text, url, regnr)
            if l and (l.price is None or l.price <= max_price):
                results.append(l)
    return results
