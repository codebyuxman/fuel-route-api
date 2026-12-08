from django.db import models


class FuelStation(models.Model):
    """A truck stop from the provided price list, with an approximate location."""

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=120)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.PositiveIntegerField(null=True, blank=True)
    price = models.DecimalField(max_digits=8, decimal_places=5, help_text="USD per gallon")
    latitude = models.FloatField()
    longitude = models.FloatField()
    # "place" / "county_subdivision" (US Census gazetteer) or "nominatim".
    geocode_source = models.CharField(max_length=32)

    class Meta:
        ordering = ["price"]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state}) ${self.price}"
