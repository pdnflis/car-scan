"""Small TOML-based configuration with environment overrides."""
import os
import tomllib
from pathlib import Path

DEFAULTS = {
    "max_price": 400_000,
    "analysis_count": 10,
    "home_name": "Malmö",
    "home_latitude": 55.6050,
    "home_longitude": 13.0038,
    "geocode_max_requests": 150,
}


def load(path: str | None = None) -> dict:
    config_path = Path(path or os.environ.get("IDSCOUT_CONFIG", ".idscout.toml"))
    data: dict = {}
    if config_path.exists():
        with config_path.open("rb") as handle:
            data = tomllib.load(handle).get("idscout", {})
    values = DEFAULTS | data
    env_map = {
        "IDSCOUT_MAX_PRICE": ("max_price", int),
        "IDSCOUT_ANALYSIS_COUNT": ("analysis_count", int),
        "IDSCOUT_HOME_NAME": ("home_name", str),
        "IDSCOUT_HOME_LATITUDE": ("home_latitude", float),
        "IDSCOUT_HOME_LONGITUDE": ("home_longitude", float),
        "IDSCOUT_GEOCODE_MAX_REQUESTS": ("geocode_max_requests", int),
    }
    for env_name, (key, converter) in env_map.items():
        if env_name in os.environ:
            values[key] = converter(os.environ[env_name])
    return values
