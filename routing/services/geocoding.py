"""Turn the user's start/finish input into coordinates.

Resolution order, cheapest first:

1. "lat,lon"                       -> used as is (no lookup)
2. "City, ST" (e.g. "Chicago, IL") -> offline US Census place list (no network)
3. anything else (street address)  -> Nominatim / OpenStreetMap (free, no key), cached
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from routing.gazetteer import Gazetteer

_LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_CITY_STATE = re.compile(r"^\s*(?P<city>[^,]+?)\s*,\s*(?P<state>[A-Za-z]{2})\s*(?:,\s*(?:USA?|United States))?\s*$")

_places: Gazetteer | None = None
_places_lock = threading.Lock()


def _gazetteer() -> Gazetteer | None:
    global _places
    if _places is None:
        with _places_lock:
            if _places is None:
                path = settings.DATA_DIR / "us_places.csv"
                _places = Gazetteer.from_compact(path) if path.exists() else Gazetteer()
    return _places

# Continental US plus Alaska/Hawaii, generously.
_US_BOUNDS = (18.0, 72.0, -180.0, -66.0)


class GeocodingError(ValueError):
    pass


@dataclass(frozen=True)
class Place:
    query: str
    label: str
    lat: float
    lon: float

    def as_dict(self):
        return {"query": self.query, "label": self.label, "lat": self.lat, "lon": self.lon}


def _in_us(lat: float, lon: float) -> bool:
    min_lat, max_lat, min_lon, max_lon = _US_BOUNDS
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def geocode(query: str) -> Place:
    query = (query or "").strip()
    if not query:
        raise GeocodingError("Location is empty.")

    m = _LATLON.match(query)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not _in_us(lat, lon):
            raise GeocodingError(f"'{query}' is not inside the USA.")
        return Place(query, query, lat, lon)

    m = _CITY_STATE.match(query)
    if m:
        hit = _gazetteer().lookup(m.group("city"), m.group("state"))
        if hit:
            return Place(query, f"{m.group('city').strip()}, {m.group('state').upper()}", hit[0], hit[1])

    key = "geocode:" + hashlib.sha1(query.lower().encode()).hexdigest()
    cached = cache.get(key)
    if cached:
        return Place(**cached)

    cfg = settings.FUEL_ROUTE
    try:
        resp = requests.get(
            f"{cfg['NOMINATIM_URL']}/search",
            params={"q": query, "countrycodes": "us", "format": "json", "limit": 1},
            headers={"User-Agent": cfg["HTTP_USER_AGENT"]},
            timeout=cfg["HTTP_TIMEOUT"],
        )
        resp.raise_for_status()
        results = resp.json()
    except requests.RequestException as exc:
        raise GeocodingError(f"Could not geocode '{query}': {exc}") from exc

    if not results:
        raise GeocodingError(f"No US location found for '{query}'.")
    hit = results[0]
    place = Place(query, hit.get("display_name", query), float(hit["lat"]), float(hit["lon"]))
    cache.set(key, place.__dict__)
    return place
