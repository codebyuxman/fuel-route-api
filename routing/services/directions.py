"""Driving route from OSRM (free public server, no key). Exactly one HTTP call per trip."""

from __future__ import annotations

from dataclasses import dataclass

import requests
from django.conf import settings

METERS_PER_MILE = 1609.344


class RoutingError(RuntimeError):
    pass


class NoRouteError(RoutingError):
    """The router answered, but there is no road between the two points."""


@dataclass(frozen=True)
class Route:
    coordinates: list  # [[lon, lat], ...] as returned by OSRM GeoJSON
    distance_miles: float
    duration_hours: float


def fetch_route(start_lat: float, start_lon: float, end_lat: float, end_lon: float) -> Route:
    cfg = settings.FUEL_ROUTE
    url = f"{cfg['OSRM_URL']}/route/v1/driving/{start_lon},{start_lat};{end_lon},{end_lat}"
    try:
        resp = requests.get(
            url,
            params={"overview": "full", "geometries": "geojson", "steps": "false", "alternatives": "false"},
            headers={"User-Agent": cfg["HTTP_USER_AGENT"]},
            timeout=cfg["HTTP_TIMEOUT"],
        )
        # OSRM answers "no route" with HTTP 400 and a JSON body, so read that first.
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code >= 500 or (resp.status_code >= 400 and "code" not in data):
            resp.raise_for_status()
    except (requests.RequestException, ValueError) as exc:
        raise RoutingError(f"Routing service unavailable: {exc}") from exc

    if data.get("code") != "Ok" or not data.get("routes"):
        raise NoRouteError(f"No drivable route between these points ({data.get('code', 'unknown error')}).")

    best = data["routes"][0]
    return Route(
        coordinates=best["geometry"]["coordinates"],
        distance_miles=best["distance"] / METERS_PER_MILE,
        duration_hours=best["duration"] / 3600,
    )
