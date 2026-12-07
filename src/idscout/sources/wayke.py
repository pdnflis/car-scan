"""Wayke dealer-listing adapter.

Wayke renders its search results server-side. Each ``article`` result exposes the listing
URL, title, mileage in Swedish mil, model year and purchase price. Pagination is followed
until the page has no next link.
"""
import re
import time
from urllib.parse import urljoin

from curl_cffi.requests import Session
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Listing

ROOT = "https://www.wayke.se"
MODELS = ("id4", "id5")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Accept-Language": "sv-SE",
}
OBJECT_RE = re.compile(r"/objekt/([0-9a-f-]+)", re.I)
SPACES = re.compile(r"[\s\u00a0\u202f]+")
MILEAGE_RE = re.compile(r"Mätarställning\s*:?\s*([\d\s\u00a0\u202f]+)\s*mil", re.I)
YEAR_RE = re.compile(r"Årsmodell\s*:?\s*(20\d{2})", re.I)
PRICE_RE = re.compile(r"Kontantpris\s*:?\s*([\d\s\u00a0\u202f]+)\s*kr", re.I)
LOCATION_RE = re.compile(r"Plats\s*:?\s*(.+?)\s+(?:Återförsäljare|Säljarplats)", re.I)


def _digits(value: str | None) -> int | None:
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    return int(digits) if digits else None


def parse_card(card) -> Listing | None:
    links = [a for a in card.css("a[href]")
             if OBJECT_RE.search(a.attributes.get("href", ""))]
    link = next((a for a in links if a.attributes.get("title")), links[0] if links else None)
    if link is None:
        return None
    href = link.attributes["href"]
    match = OBJECT_RE.search(href)
    if match is None:
        return None
    title_node = card.css_first("h2")
    title = title_node.text(strip=True) if title_node else link.text(strip=True)
    if not re.search(r"\bID\.\s*[45]\b", title, re.I):
        return None

    text = SPACES.sub(" ", card.text(separator=" ", strip=True))
    mileage = MILEAGE_RE.search(text)
    year = YEAR_RE.search(text)
    price = PRICE_RE.search(text)
    if mileage is None or price is None:
        return None
    mil = _digits(mileage.group(1))
    purchase_price = _digits(price.group(1))
    if mil is None or purchase_price is None:
        return None

    expanded_title = link.attributes.get("title") or ""
    description = SPACES.sub(" ", expanded_title).strip()
    if description.casefold().startswith(title.casefold()):
        description = description[len(title):].strip(" -")
    location_match = LOCATION_RE.search(text)
    location = location_match.group(1).strip() if location_match else None
    return Listing(
        source="wayke",
        source_id=match.group(1),
        url=urljoin(ROOT, href),
        title=title,
        price=purchase_price,
        year=int(year.group(1)) if year else None,
        mileage_km=mil * 10,
        location=location,
        description=description or None,
    )


def parse(html: str) -> list[Listing]:
    parser = HTMLParser(html)
    return [listing for listing in (parse_card(card) for card in parser.css("article"))
            if listing is not None]


def _next_page(html: str) -> str | None:
    parser = HTMLParser(html)
    link = parser.css_first('[data-testid="search-pagination-next"][href]')
    return urljoin(ROOT, link.attributes["href"]) if link is not None else None


def fetch(max_price: int, pages: int = 25, delay: float = 0.75) -> list[Listing]:
    """Fetch current ID.4/ID.5 Wayke listings up to the given price."""
    results: dict[str, Listing] = {}
    with Session(headers=HEADERS, timeout=30, impersonate="chrome") as client:
        for model in MODELS:
            url: str | None = f"{ROOT}/sok/volkswagen/{model}"
            visited: set[str] = set()
            for _ in range(pages):
                if url is None or url in visited:
                    break
                visited.add(url)
                response = client.get(url)
                if response.status_code >= 400:
                    h = response.headers
                    raise RuntimeError(
                        f"HTTP {response.status_code} for {url}; server={h.get('server')} "
                        f"cf-ray={h.get('cf-ray')} cf-mitigated={h.get('cf-mitigated')} "
                        f"body={SPACES.sub(' ', response.text[:300])!r}")
                for listing in parse(response.text):
                    if listing.price is not None and listing.price <= max_price:
                        results.setdefault(listing.source_id, listing)
                url = _next_page(response.text)
                if url is None:
                    break
                time.sleep(delay)
    return list(results.values())
