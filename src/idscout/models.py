from dataclasses import dataclass


@dataclass
class Listing:
    source: str
    source_id: str
    url: str
    title: str
    price: int | None
    year: int | None = None
    mileage_km: int | None = None
    location: str | None = None
    description: str | None = None
