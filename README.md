# Fuel Route API

A Django API that takes a start and finish anywhere in the USA and returns:

- the driving route (GeoJSON) and a link to an interactive map,
- where to stop for fuel so the trip costs as little as possible (500-mile range),
- the total money spent on fuel at 10 miles per gallon.

Built with Django 6.1 (latest stable), numpy and two free services: **OSRM** for routing and
**OpenStreetMap / Nominatim** for street-address lookup. No API keys are needed.

## Quick start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_stations      # loads data/fuel_stations_geocoded.csv (6,621 stations)
python manage.py runserver
```

```bash
curl "http://127.0.0.1:8000/api/route/?start=New York, NY&finish=Los Angeles, CA"
```

Open the `map_url` from the response in a browser to see the route and stops.
A Postman collection is in [`postman_collection.json`](postman_collection.json).

## API

### `GET /api/route/` or `POST /api/route/`

| Parameter    | Required | Example                          | Notes |
|--------------|----------|----------------------------------|-------|
| `start`      | yes      | `Chicago, IL`, `41.88,-87.63`, a street address | Must be in the USA |
| `finish`     | yes      | `Houston, TX`                    | |
| `start_fuel` | no       | `full` (default), `empty`, `20`  | Gallons in the tank at the start |

POST takes the same fields as a JSON body.

Response (trimmed):

```json
{
  "summary": {
    "distance_miles": 2810.5,
    "drive_time_hours": 50.3,
    "fuel_stops": 9,
    "gallons_purchased": 231.05,
    "total_fuel_cost": 707.49,
    "trip_fuel_gallons": 281.05,
    "assumptions": { "max_range_miles": 500, "miles_per_gallon": 10, "start_fuel_miles": 500,
                     "corridor_miles": 5, "price_tolerance_per_gallon": 0.05, "stations_considered": 349 }
  },
  "fuel_stops": [
    { "stop": 1, "name": "SHEETZ #639", "city": "Youngstown", "state": "OH", "mile_marker": 395.6,
      "miles_off_route": 3.9, "price_per_gallon": 3.059, "gallons": 35.65, "cost": 109.07,
      "lat": 41.0991, "lon": -80.6459 }
  ],
  "route": { "type": "Feature", "geometry": { "type": "LineString", "coordinates": [[-73.94, 40.66], "..."] } },
  "map_url": "http://127.0.0.1:8000/map/a40e5605a5eaac4a/",
  "routing_api_calls": 1,
  "compute_ms": 1650
}
```

Errors return JSON `{"error": "..."}` with `400` (bad input), `422` (no road, or a gap
of more than 500 miles with no station) or `502` (routing service down).

### `GET /map/<key>/`

An HTML page (Leaflet + OpenStreetMap tiles) with the route, start/finish markers and numbered
fuel stops. It reads the plan the API already computed, so it makes **no** extra routing calls.

## How it works

1. **Locations.** `"lat,lon"` is used directly. `"City, ST"` is resolved offline from the US
   Census place list (`data/us_places.csv`). Only other free text (street addresses) goes to
   Nominatim, and results are cached.
2. **One routing call.** A single OSRM request returns the full route geometry and distance.
3. **Stations on the route.** The route is resampled to a point every mile. Stations inside the
   route's bounding box are matched to their nearest route point with a vectorised numpy
   distance calculation, and kept if they're within 5 miles. That gives each station a mile
   marker. This step takes about 40 ms for a coast-to-coast trip.
4. **Cheapest plan.** A greedy algorithm that is optimal for this problem:
   - at a station, if a cheaper one is within 500 miles, buy just enough fuel to reach it;
   - otherwise fill the tank and drive to the cheapest station in range;
   - the destination counts as a free "station", so it never buys more than the trip needs.

   A test compares it against brute force to check it finds the true minimum.
5. **Caching.** Results are cached by query, so a repeated request returns in a few ms and the
   map page is free.

### Speed

All station data lives in memory (loaded at startup). Typical times on a laptop:

| Trip | First request | Repeat |
|------|---------------|--------|
| New York, NY → Los Angeles, CA (2,810 mi) | ~1.7–3 s | < 10 ms |
| Chicago, IL → Denver, CO (1,003 mi) | ~1.7 s | < 10 ms |

Almost all of the first-request time is the one call to the public OSRM demo server. Our own
work (matching and planning) is about 40 ms. Pointing `OSRM_URL` at a self-hosted OSRM
would bring a full request well under half a second.

## Data preparation

The price list only gives highway-exit addresses (`"I-44, EXIT 283 & US-69"`), which street
geocoders can't match, but every row has a city and state. `python manage.py geocode_stations`
places each stop at its town using the US Census Gazetteer (97% of rows match offline). The
remaining 145 towns are looked up once with Nominatim (cached in `data/nominatim_cache.json`).
It also drops Canadian rows (not reachable on a US-only trip) and duplicate station IDs,
keeping the cheapest price. The output, `data/fuel_stations_geocoded.csv`, is committed, so you
only need `load_stations`. To rebuild from scratch, put the 2025 Census Gazetteer "place" and
"county subdivision" files in `data/raw/` and run `geocode_stations`.

## Assumptions and trade-offs

- **Starting fuel:** the truck starts with a full tank (500 miles) by default, and
  `total_fuel_cost` is what's spent at stops along the way. Use `start_fuel=empty` to pay for
  fuel from the start (it keeps a 25-mile reserve to reach the first pump), or pass a number of
  gallons. `trip_fuel_gallons` shows the fuel the whole trip burns.
- **"On the route"** means within 5 miles of it (`CORRIDOR_MILES`). Station positions are
  town-level, so `miles_off_route` is approximate. The short detour to the pump isn't added to
  the distance.
- **Fewer, sensible stops:** the exact optimum sometimes stops for 0.1 gallons to save a
  fraction of a cent. A $0.05/gal tolerance (`PRICE_TOLERANCE`, set to `0` for the exact
  optimum) cuts stops by about 40% for well under 1% extra cost.
- **Map links** last as long as the server's in-memory cache (a day). Use Redis or Memcached for
  more than one process.

## Tests

```bash
python manage.py test
```

Covers the planner (short trips, buy-just-enough, skipping expensive stations, impossible gaps,
brute-force optimality, tolerance), input parsing, and the API end to end with routing mocked
(including "exactly one routing call" and the cached map page).

## Project layout

```
config/                     Django settings and URLs
routing/
  models.py                 FuelStation
  views.py, urls.py         /api/route/ and /map/<key>/
  services/
    geocoding.py            lat,lon -> Census place list -> Nominatim
    directions.py           OSRM client (one call)
    stations.py             in-memory numpy station index
    geo.py                  distance and polyline helpers
    planner.py              route corridor matching and cheapest-fuel greedy
    trip.py                 ties it together and caches the result
  management/commands/      geocode_stations, load_stations
  templates/routing/map.html
data/                       price list, geocoded stations, place list
```
