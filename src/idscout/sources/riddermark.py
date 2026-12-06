"""Riddermark Bil adapter (dealer stock).

The VW stock page embeds every car as JSON in <script id="__NEXT_DATA__"> under
props.pageProps.carsJson, including price, model year, mileage (in Swedish mil = 10 km),
battery size and price-change fields, so no per-car requests are needed.
"""
import json

import httpx
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Listing

ROOT = "https://www.riddermarkbil.se"
LIST_URL = f"{ROOT}/bilar/volkswagen/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept-Language": "sv-SE",
}
MODELS = {"ID.4", "ID.5"}


def _description(c: dict) -> str:
    parts = [c.get("carName"), c.get("modelDescription")]
    if c.get("batteryCapacityGross"):
        parts.append(f"Batteri {c['batteryCapacityGross']} kWh brutto")
    if c.get("electricWltpRange"):
        parts.append(f"WLTP {c['electricWltpRange']} km")
    if c.get("gearboxType"):
        parts.append(c["gearboxType"])
    if (c.get("towbarDetails") or {}).get("hasTowbar"):
        parts.append("Dragkrok")
    if c.get("initialPrice") and c.get("price") and c["initialPrice"] != c["price"]:
        parts.append(f"Ursprungspris {c['initialPrice']} kr")
    if c.get("vinNumber"):
        parts.append(f"VIN {c['vinNumber']}")
    return ". ".join(str(p) for p in parts if p)


def parse(html: str) -> list[Listing]:
    tag = HTMLParser(html).css_first("script#__NEXT_DATA__")
    if tag is None:
        return []
    cars = json.loads(tag.text())["props"]["pageProps"].get("carsJson", [])
    out = []
    for c in cars:
        if c.get("model") not in MODELS or c.get("isSold") or not c.get("price"):
            continue
        plate = c["licenseplate"].upper()
        mil = c.get("mileage")
        out.append(Listing(
            source="riddermark", source_id=plate,
            url=f"{ROOT}/kopa-bil/volkswagen/{plate.lower()}/",
            title=c.get("title") or c.get("carName") or "",
            price=int(c["price"]), year=c.get("modelYear"),
            mileage_km=int(mil) * 10 if mil is not None else None,
            location=(c.get("location") or {}).get("name"),
            description=_description(c),
        ))
    return out


def fetch(max_price: int) -> list[Listing]:
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as c:
        r = c.get(LIST_URL)
        r.raise_for_status()
    return [l for l in parse(r.text) if l.price <= max_price]
