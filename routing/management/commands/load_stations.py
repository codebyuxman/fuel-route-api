"""Load data/fuel_stations_geocoded.csv into the database.

    python manage.py load_stations
"""

import csv
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from routing.models import FuelStation
from routing.services import stations as station_index

GEOCODED_CSV = settings.DATA_DIR / "fuel_stations_geocoded.csv"


class Command(BaseCommand):
    help = "Replace all fuel stations with the contents of the geocoded CSV."

    @transaction.atomic
    def handle(self, *args, **opts):
        with open(GEOCODED_CSV, encoding="utf-8", newline="") as fh:
            objs = [
                FuelStation(
                    opis_id=int(r["opis_id"]),
                    name=r["name"],
                    address=r["address"],
                    city=r["city"],
                    state=r["state"],
                    rack_id=int(r["rack_id"]) if r["rack_id"] else None,
                    price=Decimal(r["price"]),
                    latitude=float(r["latitude"]),
                    longitude=float(r["longitude"]),
                    geocode_source=r["geocode_source"],
                )
                for r in csv.DictReader(fh)
            ]
        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(objs, batch_size=1000)
        station_index.reset()
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(objs)} stations."))
