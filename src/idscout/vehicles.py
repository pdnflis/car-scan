"""Normalized attributes and duplicate identities for VW ID listings."""
import re
from collections.abc import Iterable

VIN_RE = re.compile(r"\bVIN\s*[:=]?\s*([A-HJ-NPR-Z0-9]{17})\b", re.I)
MODEL_RE = re.compile(r"\bID\.?\s*([45])\b", re.I)
BATTERY_RE = re.compile(r"\b(52|58|77|82)\s*kWh\b", re.I)
REG_RE = re.compile(r"\b([A-HJ-NPR-UW-Z]{3})\s?(\d{2}[A-HJ-NPR-Z])\b", re.I)


def model_family(row: dict) -> str | None:
    match = MODEL_RE.search(f"{row.get('title') or ''} {row.get('description') or ''}")
    return f"ID.{match.group(1)}" if match else None


def trim(row: dict) -> str | None:
    text = f"{row.get('title') or ''} {row.get('description') or ''}"
    if re.search(r"\bGTX\b", text, re.I):
        return "GTX"
    if re.search(r"Pro Performance|\bPerformance\b", text, re.I):
        return "Pro Performance"
    if re.search(r"\bPro\b", text, re.I):
        return "Pro"
    if re.search(r"\bPure\b", text, re.I):
        return "Pure"
    return None


def battery_kwh(row: dict) -> int | None:
    match = BATTERY_RE.search(f"{row.get('title') or ''} {row.get('description') or ''}")
    if not match:
        return None
    value = int(match.group(1))
    # Riddermark descriptions often quote the gross 82 kWh pack, which is 77 kWh usable.
    return 77 if value == 82 else value


def has_heat_pump(row: dict) -> bool | None:
    text = f"{row.get('title') or ''} {row.get('description') or ''}"
    if re.search(r"värmepump|\bheat\s*pump\b", text, re.I):
        return True
    # A generic no/unknown cannot safely be converted to False from abbreviated ads.
    return None


def has_all_wheel_drive(row: dict) -> bool | None:
    text = f"{row.get('title') or ''} {row.get('description') or ''}"
    if re.search(r"\bGTX\b|4MOTION|\b4M\b", text, re.I):
        return True
    if trim(row) in {"Pure", "Pro", "Pro Performance"}:
        return False
    return None


def vin(row: dict) -> str | None:
    match = VIN_RE.search(row.get("description") or "")
    return match.group(1).upper() if match else None


def registration(row: dict) -> str | None:
    if row.get("source") == "riddermark":
        candidate = str(row.get("source_id") or "").replace(" ", "").upper()
        if re.fullmatch(r"[A-Z]{3}\d{2}[A-Z]", candidate):
            return candidate
    match = REG_RE.search(f"{row.get('title') or ''} {row.get('description') or ''}")
    return f"{match.group(1)}{match.group(2)}".upper() if match else None


def attributes(row: dict) -> dict:
    return {
        "model_family": model_family(row),
        "trim": trim(row),
        "battery_kwh": battery_kwh(row),
        "has_heat_pump": has_heat_pump(row),
        "has_all_wheel_drive": has_all_wheel_drive(row),
        "vin": vin(row),
        "registration": registration(row),
    }


def duplicate_key(row: dict) -> tuple:
    """Identify the same physical vehicle across dealer and marketplace copies."""
    if vehicle_vin := vin(row):
        return ("vin", vehicle_vin)
    if reg := registration(row):
        return ("registration", reg)
    # Exact mileage plus model/year/trim is highly distinctive in this narrow catalogue.
    return (
        "fuzzy",
        model_family(row),
        row.get("year"),
        row.get("mileage_km"),
        trim(row),
    )


def group_duplicates(rows: Iterable[dict]) -> list[list[dict]]:
    keyed: dict[tuple, list[dict]] = {}
    for row in rows:
        keyed.setdefault(duplicate_key(row), []).append(row)
    groups: list[list[dict]] = []
    for group in keyed.values():
        # Do not merge exact-spec matches whose asking prices are implausibly different.
        if len(group) > 1 and group[0].get("year") is not None:
            prices = [r["price"] for r in group if r.get("price") is not None]
            if prices and max(prices) - min(prices) > 20_000:
                groups.extend([[row] for row in group])
                continue
        groups.append(group)
    return groups
