"""Choose where to refuel along a route so the trip costs as little as possible.

Two steps:

1. `corridor_stations` keeps stations within a few miles of the route and gives
   each one a "mile marker": how far along the route it is.
2. `plan_fuel_stops` runs the classic greedy that is optimal for this problem
   (a vehicle that can buy any amount of fuel at stations along a line):

   * At a station, look ahead one full tank. If there's a cheaper station in
     reach, buy only enough to get there.
   * Otherwise fill the tank here (it's the cheapest fuel you can reach) and
     drive to the cheapest station within range.

   The destination is treated as a free "station", so we never buy more fuel
   than the trip needs.

   With `price_tolerance=0` this is the exact cost optimum, but it happily stops
   for 0.1 gal to save a fraction of a cent. A small tolerance (a station only
   counts as "cheaper" if it beats the current price by that much) removes those
   pointless stops at a cost of at most tolerance x tank size per decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .geo import cumulative_miles, nearest_points, resample_indices
from .stations import StationIndex

MILES_PER_DEGREE_LAT = 69.0


class PlanningError(ValueError):
    pass


@dataclass(frozen=True)
class Candidate:
    station_id: int
    mile: float  # distance along the route
    price: float  # USD per gallon
    offset_miles: float  # straight-line distance from the route


@dataclass
class FuelStop:
    candidate: Candidate
    gallons: float
    cost: float


@dataclass
class FuelPlan:
    stops: list[FuelStop] = field(default_factory=list)

    @property
    def total_gallons(self) -> float:
        return sum(s.gallons for s in self.stops)

    @property
    def total_cost(self) -> float:
        return sum(s.cost for s in self.stops)


def corridor_stations(
    coordinates: list,
    route_miles: float,
    index: StationIndex,
    corridor_miles: float,
    sample_step_miles: float = 1.0,
) -> list[Candidate]:
    """Stations within `corridor_miles` of the route, ordered by mile marker."""
    if len(index) == 0 or len(coordinates) < 2:
        return []
    coords = np.asarray(coordinates, dtype=float)
    lons, lats = coords[:, 0], coords[:, 1]

    cum = cumulative_miles(lats, lons)
    # Scale our haversine length to the router's road distance so marks line up.
    scale = route_miles / cum[-1] if cum[-1] > 0 else 1.0
    keep = resample_indices(cum, sample_step_miles)
    s_lats, s_lons, s_cum = lats[keep], lons[keep], cum[keep] * scale

    pad_lat = corridor_miles / MILES_PER_DEGREE_LAT
    pad_lon = corridor_miles / (MILES_PER_DEGREE_LAT * max(np.cos(np.radians(np.max(np.abs(lats)))), 0.2))
    near = index.in_bbox(lats.min() - pad_lat, lats.max() + pad_lat, lons.min() - pad_lon, lons.max() + pad_lon)
    if near.size == 0:
        return []

    nearest, dist = nearest_points(index.lats[near], index.lons[near], s_lats, s_lons)
    inside = dist <= corridor_miles
    found = [
        Candidate(
            station_id=int(index.ids[near[k]]),
            mile=float(s_cum[nearest[k]]),
            price=float(index.prices[near[k]]),
            offset_miles=float(dist[k]),
        )
        for k in np.nonzero(inside)[0]
    ]
    found.sort(key=lambda c: (c.mile, c.price))
    return found


def plan_fuel_stops(
    candidates: list[Candidate],
    route_miles: float,
    max_range_miles: float,
    miles_per_gallon: float,
    start_fuel_miles: float,
    price_tolerance: float = 0.0,
) -> FuelPlan:
    """Cheapest refuelling plan. Raises PlanningError if the trip is impossible."""
    plan = FuelPlan()
    fuel = min(max(start_fuel_miles, 0.0), max_range_miles)  # fuel measured in miles of range
    if fuel >= route_miles:
        return plan

    stations = [c for c in candidates if 0.0 <= c.mile <= route_miles]
    # Destination as a free sentinel so the look-ahead never over-buys.
    destination = Candidate(station_id=-1, mile=route_miles, price=0.0, offset_miles=0.0)
    nodes = stations + [destination]

    # Leave the start: we can't buy here, so drive to the cheapest station we can reach.
    reachable = [n for n in stations if n.mile <= fuel]
    if not reachable:
        raise PlanningError(
            f"No fuel station within {fuel:.0f} miles of the start along the route."
        )
    current = min(reachable, key=lambda n: (n.price, -n.mile))
    fuel -= current.mile

    while current is not destination:
        window = [n for n in nodes if current.mile < n.mile <= current.mile + max_range_miles]
        if not window:
            raise PlanningError(
                f"No fuel station within {max_range_miles:.0f} miles after mile {current.mile:.0f} "
                f"({_label(current)}); the trip can't be completed with this price list."
            )
        cheaper = next((n for n in window if n.price < current.price - price_tolerance), None)
        if cheaper is not None:
            target = cheaper
            needed = target.mile - current.mile
            buy = max(0.0, needed - fuel)
        else:
            # Fill up here, then head for the cheapest fuel in range. Among stations
            # priced within the tolerance of that minimum, take the farthest one.
            best = min(n.price for n in window)
            target = max((n for n in window if n.price <= best + price_tolerance), key=lambda n: n.mile)
            buy = max_range_miles - fuel

        if buy > 1e-9:
            gallons = buy / miles_per_gallon
            plan.stops.append(FuelStop(current, gallons, gallons * current.price))
            fuel += buy
        fuel -= target.mile - current.mile
        current = target

    return plan


def _label(c: Candidate) -> str:
    return "start" if c.station_id == -1 else f"station {c.station_id}"
