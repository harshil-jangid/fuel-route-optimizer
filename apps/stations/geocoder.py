import csv
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from django.db import transaction

from apps.core.text import compact_city_key
from apps.stations.models import City, GeocodeSource, TruckStop

logger = logging.getLogger(__name__)

_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
_NOMINATIM_USER_AGENT = "fuel-route-optimizer/0.1 (offline-city-seed)"
_NOMINATIM_MIN_DELAY_SECONDS = 1.05


@dataclass(frozen=True, slots=True)
class GazetteerEntry:
    lat: float
    lng: float
    land_area_sqmi: float


@dataclass(frozen=True, slots=True)
class GeocodeStats:
    already_geocoded: int
    matched_gazetteer: int
    matched_nominatim: int
    unmatched: int
    unmatched_cities: tuple[str, ...]


def load_gazetteer_index(
    path: Path,
) -> tuple[dict[tuple[str, str], GazetteerEntry], dict[tuple[str, str], GazetteerEntry]]:
    exact: dict[tuple[str, str], GazetteerEntry] = {}
    compact: dict[tuple[str, str], GazetteerEntry] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            state = row["state"].strip().upper()
            name_key = row["name_key"].strip()
            entry = GazetteerEntry(
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                land_area_sqmi=float(row["land_area_sqmi"]),
            )
            exact[(state, name_key)] = entry
            ckey = compact_city_key(name_key)
            existing = compact.get((state, ckey))
            if existing is None or entry.land_area_sqmi > existing.land_area_sqmi:
                compact[(state, ckey)] = entry
    return exact, compact


def _query_nominatim(
    client: httpx.Client,
    city: City,
    sleep_fn: Callable[[float], None],
) -> tuple[float, float] | None:
    params = {
        "city": city.name,
        "state": city.state,
        "country": "United States",
        "countrycodes": "us",
        "format": "jsonv2",
        "limit": "1",
    }
    response = client.get(_NOMINATIM_URL, params=params)
    if response.status_code != 200:
        logger.warning("Nominatim HTTP %s for %s, %s", response.status_code, city.name, city.state)
        return None
    payload = response.json()
    if not payload:
        sleep_fn(_NOMINATIM_MIN_DELAY_SECONDS)
        fallback = client.get(
            _NOMINATIM_URL,
            params={
                "q": f"{city.name}, {city.state}, USA",
                "countrycodes": "us",
                "format": "jsonv2",
                "limit": "1",
            },
        )
        if fallback.status_code != 200:
            return None
        payload = fallback.json()
        if not payload:
            return None
    lat, lng = float(payload[0]["lat"]), float(payload[0]["lon"])
    if not (24.0 <= lat <= 49.6 and -125.0 <= lng <= -66.5):
        return None
    return lat, lng


def write_city_coordinates_csv(output_path: Path) -> int:
    geocoded = City.objects.filter(lat__isnull=False, lng__isnull=False).order_by(
        "state", "name_key"
    )
    rows = list(geocoded)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["state", "name_key", "lat", "lng", "land_area_sqmi", "source"])
        for city in rows:
            area_str = f"{city.land_area_sqmi:.3f}" if city.land_area_sqmi is not None else ""
            writer.writerow(
                [
                    city.state,
                    city.name_key,
                    f"{city.lat:.6f}",
                    f"{city.lng:.6f}",
                    area_str,
                    city.geocode_source or GeocodeSource.GAZETTEER,
                ]
            )
    return len(rows)


def sync_truckstop_coordinates() -> int:
    updated = 0
    stops = list(
        TruckStop.objects.select_related("city").filter(
            city__lat__isnull=False,
            city__lng__isnull=False,
        )
    )
    changed: list[TruckStop] = []
    for stop in stops:
        if stop.lat != stop.city.lat or stop.lng != stop.city.lng:
            stop.lat = stop.city.lat
            stop.lng = stop.city.lng
            changed.append(stop)
    if changed:
        TruckStop.objects.bulk_update(changed, ["lat", "lng"], batch_size=1000)
        updated = len(changed)
    return updated


def geocode_cities(
    gazetteer_path: Path,
    output_csv: Path,
    *,
    use_nominatim: bool = True,
    client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> GeocodeStats:
    exact, compact = load_gazetteer_index(gazetteer_path)
    all_cities = list(City.objects.all().order_by("state", "name_key"))

    already_geocoded = 0
    matched_gazetteer = 0
    matched_nominatim = 0
    to_save: list[City] = []
    still_missing: list[City] = []

    for city in all_cities:
        if city.lat is not None and city.lng is not None:
            already_geocoded += 1
            continue
        entry = exact.get((city.state, city.name_key)) or compact.get(
            (city.state, compact_city_key(city.name_key))
        )
        if entry is not None:
            city.lat = entry.lat
            city.lng = entry.lng
            city.land_area_sqmi = entry.land_area_sqmi
            city.geocode_source = GeocodeSource.GAZETTEER
            to_save.append(city)
            matched_gazetteer += 1
        else:
            still_missing.append(city)

    unmatched_labels: list[str] = []
    if still_missing and use_nominatim:
        owned_client = client is None
        http = client or httpx.Client(
            headers={"User-Agent": _NOMINATIM_USER_AGENT},
            timeout=10.0,
        )
        try:
            for idx, city in enumerate(still_missing):
                if idx > 0:
                    sleep_fn(_NOMINATIM_MIN_DELAY_SECONDS)
                try:
                    point = _query_nominatim(http, city, sleep_fn)
                except httpx.HTTPError as exc:
                    logger.warning("Nominatim error for %s, %s: %s", city.name, city.state, exc)
                    point = None
                if point is not None:
                    city.lat, city.lng = point
                    city.geocode_source = GeocodeSource.NOMINATIM
                    to_save.append(city)
                    matched_nominatim += 1
                else:
                    unmatched_labels.append(f"{city.name}, {city.state}")
        finally:
            if owned_client:
                http.close()
    else:
        unmatched_labels.extend(f"{city.name}, {city.state}" for city in still_missing)

    with transaction.atomic():
        if to_save:
            City.objects.bulk_update(
                to_save,
                ["lat", "lng", "land_area_sqmi", "geocode_source"],
                batch_size=1000,
            )
        sync_truckstop_coordinates()

    write_city_coordinates_csv(output_csv)

    return GeocodeStats(
        already_geocoded=already_geocoded,
        matched_gazetteer=matched_gazetteer,
        matched_nominatim=matched_nominatim,
        unmatched=len(unmatched_labels),
        unmatched_cities=tuple(unmatched_labels),
    )
