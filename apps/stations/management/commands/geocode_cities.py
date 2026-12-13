from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from apps.stations.geocoder import geocode_cities


class Command(BaseCommand):
    help = "Geocode cities lacking coordinates via Census Gazetteer and optional Nominatim."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--gazetteer",
            type=Path,
            default=settings.DATA_DIR / "us_places.csv",
            help="Path to the trimmed Census Gazetteer CSV.",
        )
        parser.add_argument(
            "--output",
            type=Path,
            default=settings.DATA_DIR / "city_coordinates.csv",
            help="Output path for the committed city coordinates seed CSV.",
        )
        parser.add_argument(
            "--no-nominatim",
            action="store_true",
            help="Skip Nominatim fallback for cities missing from the Gazetteer.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        stats = geocode_cities(
            gazetteer_path=options["gazetteer"],
            output_csv=options["output"],
            use_nominatim=not options["no_nominatim"],
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Geocoding complete: {stats.already_geocoded} existing, "
                f"{stats.matched_gazetteer} gazetteer, {stats.matched_nominatim} nominatim, "
                f"{stats.unmatched} unmatched."
            )
        )
        if stats.unmatched_cities:
            self.stderr.write("Unmatched cities: " + ", ".join(stats.unmatched_cities[:25]))
