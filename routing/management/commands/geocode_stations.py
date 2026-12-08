"""One-time data prep: attach coordinates to every station in the price list.

Writes data/fuel_stations_geocoded.csv, which is committed to the repo, so the
API never geocodes stations at request time and nobody has to re-run this.

    python manage.py geocode_stations
"""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from routing.gazetteer import Gazetteer

RAW_DIR = settings.DATA_DIR / "raw"
SOURCE_CSV = settings.DATA_DIR / "fuel-prices-for-be-assessment.csv"
OUTPUT_CSV = settings.DATA_DIR / "fuel_stations_geocoded.csv"
CACHE_FILE = settings.DATA_DIR / "nominatim_cache.json"
FIELDS = ["opis_id", "name", "address", "city", "state", "rack_id", "price", "latitude", "longitude", "geocode_source"]


class Command(BaseCommand):
    help = "Geocode the fuel price list (US Census gazetteer, Nominatim fallback)."

    def add_arguments(self, parser):
        parser.add_argument("--no-nominatim", action="store_true", help="Skip the online fallback.")

    def handle(self, *args, **opts):
        gaz = Gazetteer()
        gaz.load(RAW_DIR / "2025_Gaz_place_national.txt", "place", 0)
        gaz.load(RAW_DIR / "2025_Gaz_cousubs_national.txt", "county_subdivision", 2)
        gaz.save_compact(settings.DATA_DIR / "us_places.csv")

        cache: dict[str, list[float] | None] = {}
        if CACHE_FILE.exists():
            cache = json.loads(CACHE_FILE.read_text())

        # Keep the cheapest row per OPIS id (the list repeats some stops under two names).
        stations: dict[int, dict] = {}
        skipped_non_us = 0
        with open(SOURCE_CSV, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                state = row["State"].strip().upper()
                if state not in gaz.states:  # Canadian provinces etc.
                    skipped_non_us += 1
                    continue
                opis_id = int(row["OPIS Truckstop ID"])
                price = float(row["Retail Price"])
                if opis_id in stations and stations[opis_id]["price"] <= price:
                    continue
                stations[opis_id] = {
                    "opis_id": opis_id,
                    "name": row["Truckstop Name"].strip(),
                    "address": row["Address"].strip(),
                    "city": row["City"].strip(),
                    "state": state,
                    "rack_id": row["Rack ID"].strip(),
                    "price": price,
                }

        unresolved = 0
        last_call = 0.0
        session = requests.Session()
        session.headers["User-Agent"] = settings.FUEL_ROUTE["HTTP_USER_AGENT"]
        for st in stations.values():
            hit = gaz.lookup(st["city"], st["state"])
            if hit:
                st["latitude"], st["longitude"], st["geocode_source"] = hit
                continue
            key = f"{st['city']}|{st['state']}"
            if key not in cache and not opts["no_nominatim"]:
                wait = 1.1 - (time.monotonic() - last_call)  # Nominatim policy: max 1 req/s
                if wait > 0:
                    time.sleep(wait)
                last_call = time.monotonic()
                resp = session.get(
                    f"{settings.FUEL_ROUTE['NOMINATIM_URL']}/search",
                    params={"city": st["city"], "state": st["state"], "country": "USA", "format": "json", "limit": 1},
                    timeout=settings.FUEL_ROUTE["HTTP_TIMEOUT"],
                )
                resp.raise_for_status()
                data = resp.json()
                cache[key] = [float(data[0]["lat"]), float(data[0]["lon"])] if data else None
                CACHE_FILE.write_text(json.dumps(cache, indent=0, sort_keys=True))
            coords = cache.get(key)
            if coords:
                st["latitude"], st["longitude"], st["geocode_source"] = coords[0], coords[1], "nominatim"
            else:
                unresolved += 1

        rows = [s for s in stations.values() if "latitude" in s]
        with open(OUTPUT_CSV, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDS)
            writer.writeheader()
            for s in sorted(rows, key=lambda s: s["opis_id"]):
                writer.writerow({k: s[k] for k in FIELDS})

        self.stdout.write(self.style.SUCCESS(
            f"Wrote {len(rows)} stations to {Path(OUTPUT_CSV).name} "
            f"({unresolved} unresolved, {skipped_non_us} non-US rows skipped)."
        ))
