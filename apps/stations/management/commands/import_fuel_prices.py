from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from apps.stations.importer import import_fuel_prices


class Command(BaseCommand):
    help = "Import fuel prices CSV into City and TruckStop tables idempotently."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "csv_path",
            nargs="?",
            type=Path,
            default=settings.DATA_DIR / "fuel-prices.csv",
            help="Path to the OPIS fuel prices CSV file.",
        )
        parser.add_argument(
            "--coordinates",
            type=Path,
            default=settings.DATA_DIR / "city_coordinates.csv",
            help="Path to the seeded city coordinates CSV file.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        csv_path: Path = options["csv_path"]
        coordinates_path: Path = options["coordinates"]
        stats = import_fuel_prices(csv_path, coordinates_path)
        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {stats.stations_upserted} stations across {stats.cities_total} cities "
                f"({stats.cities_geocoded} geocoded, {stats.rows_dropped_non_us} non-US dropped, "
                f"{stats.rows_dropped_duplicate} exact dupes dropped, "
                f"{stats.stations_deleted} stale deleted)."
            )
        )
