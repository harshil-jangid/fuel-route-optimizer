from decimal import Decimal
from typing import ClassVar

from django.db import models


class GeocodeSource(models.TextChoices):
    GAZETTEER = "gazetteer", "Census Gazetteer"
    NOMINATIM = "nominatim", "Nominatim"
    MANUAL = "manual", "Manual"


class City(models.Model):
    name = models.CharField(max_length=120)
    name_key = models.CharField(max_length=120)
    state = models.CharField(max_length=2)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    land_area_sqmi = models.FloatField(null=True, blank=True)
    geocode_source = models.CharField(
        max_length=16,
        choices=GeocodeSource.choices,
        blank=True,
        default="",
    )

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["state", "name_key"],
                name="uniq_city_state_name_key",
            ),
        ]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["state", "name_key"], name="idx_city_state_name_key"),
        ]

    def __str__(self) -> str:
        return f"{self.name}, {self.state}"


class TruckStop(models.Model):
    opis_id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    city = models.ForeignKey(City, on_delete=models.PROTECT, related_name="truck_stops")
    rack_id = models.IntegerField()
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    price = models.DecimalField(max_digits=9, decimal_places=6)
    price_observations = models.PositiveSmallIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=models.Q(price__gt=Decimal("0")),
                name="truckstop_price_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.opis_id})"
