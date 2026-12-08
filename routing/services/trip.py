"""Glue: geocode -> one routing call -> corridor stations -> cheapest fuel plan."""

from __future__ import annotations

import hashlib
import time

from django.conf import settings
from django.core.cache import cache

from . import stations as station_index
from .directions import fetch_route
from .geo import simplify
from .geocoding import geocode
from .planner import corridor_stations, plan_fuel_stops


def parse_start_fuel(value, max_range_miles: float, mpg: float) -> float:
    """'full' (default), 'empty', or a number of gallons -> miles of range."""
    if value in (None, "", "full"):
        return max_range_miles
    if value == "empty":
        return 0.0
    try:
        gallons = float(value)
    except (TypeError, ValueError):
        raise ValueError("start_fuel must be 'full', 'empty' or a number of gallons.")
    if gallons < 0:
        raise ValueError("start_fuel can't be negative.")
    return min(gallons * mpg, max_range_miles)


def trip_key(start: str, finish: str, start_fuel) -> str:
    raw = (
        f"{start.strip().lower()}|{finish.strip().lower()}|{start_fuel or 'full'}"
        f"|{settings.FUEL_ROUTE['CORRIDOR_MILES']}|{settings.FUEL_ROUTE['PRICE_TOLERANCE']}"
    )
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def plan_trip(start: str, finish: str, start_fuel=None) -> dict:
    """Full plan as a JSON-ready dict. Cached, so the map view reuses it for free."""
    key = "trip:" + trip_key(start, finish, start_fuel)
    cached = cache.get(key)
    if cached:
        return {**cached, "cached": True}

    t0 = time.perf_counter()
    cfg = settings.FUEL_ROUTE
    max_range, mpg = cfg["MAX_RANGE_MILES"], cfg["MILES_PER_GALLON"]
    start_fuel_miles = parse_start_fuel(start_fuel, max_range, mpg)

    origin = geocode(start)
    destination = geocode(finish)
    route = fetch_route(origin.lat, origin.lon, destination.lat, destination.lon)  # the only routing call

    index = station_index.get_index()
    corridor = cfg["CORRIDOR_MILES"]
    candidates = corridor_stations(route.coordinates, route.distance_miles, index, corridor)
    # "Empty" still means enough reserve to reach the first pump.
    usable_start = start_fuel_miles or cfg["EMPTY_TANK_RESERVE_MILES"]
    plan = plan_fuel_stops(candidates, route.distance_miles, max_range, mpg, usable_start, cfg["PRICE_TOLERANCE"])

    stops = []
    for n, s in enumerate(plan.stops, start=1):
        rec = index.records[s.candidate.station_id]
        stops.append({
            "stop": n,
            "name": rec["name"],
            "address": rec["address"],
            "city": rec["city"],
            "state": rec["state"],
            "lat": rec["latitude"],
            "lon": rec["longitude"],
            "mile_marker": round(s.candidate.mile, 1),
            "miles_off_route": round(s.candidate.offset_miles, 1),
            "price_per_gallon": round(s.candidate.price, 3),
            "gallons": round(s.gallons, 2),
            "cost": round(s.cost, 2),
        })

    coords = simplify(route.coordinates, cfg["MAX_RESPONSE_POINTS"])
    result = {
        "start": origin.as_dict(),
        "finish": destination.as_dict(),
        "summary": {
            "distance_miles": round(route.distance_miles, 1),
            "drive_time_hours": round(route.duration_hours, 1),
            "fuel_stops": len(stops),
            "gallons_purchased": round(plan.total_gallons, 2),
            "total_fuel_cost": round(plan.total_cost, 2),
            "trip_fuel_gallons": round(route.distance_miles / mpg, 2),
            "assumptions": {
                "max_range_miles": max_range,
                "miles_per_gallon": mpg,
                "start_fuel_miles": start_fuel_miles,
                "corridor_miles": corridor,
                "price_tolerance_per_gallon": cfg["PRICE_TOLERANCE"],
                "stations_considered": len(candidates),
            },
        },
        "fuel_stops": stops,
        "route": {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coords},
            "properties": {"source": "OSRM", "points": len(coords), "original_points": len(route.coordinates)},
        },
        "map_key": key.split(":", 1)[1],
        "compute_ms": round((time.perf_counter() - t0) * 1000),
        "routing_api_calls": 1,
    }
    cache.set(key, result)
    cache.set("map:" + result["map_key"], result)
    return {**result, "cached": False}


def cached_trip(map_key: str) -> dict | None:
    return cache.get("map:" + map_key)
