import csv
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction

from apps.core.text import CONTIGUOUS_US_STATES, collapse_whitespace, normalize_city_name
from apps.stations.models import City, GeocodeSource, TruckStop

_PRICE_QUANT = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class CityCoordinate:
    lat: float
    lng: float
    land_area_sqmi: float | None
    source: str


@dataclass(frozen=True, slots=True)
class ParsedStation:
    opis_id: int
    name: str
    address: str
    city_name: str
    city_key: str
    state: str
    rack_id: int
    price: Decimal
    price_observations: int


@dataclass(frozen=True, slots=True)
class ParseResult:
    stations: tuple[ParsedStation, ...]
    rows_read: int
    rows_dropped_non_us: int
    rows_dropped_duplicate: int
    rows_dropped_invalid_price: int


@dataclass(frozen=True, slots=True)
class ImportStats:
    rows_read: int
    rows_dropped_non_us: int
    rows_dropped_duplicate: int
    rows_dropped_invalid_price: int
    cities_total: int
    cities_geocoded: int
    stations_upserted: int
    stations_deleted: int


def load_city_coordinates(path: Path) -> dict[tuple[str, str], CityCoordinate]:
    if not path.exists():
        return {}
    coords: dict[tuple[str, str], CityCoordinate] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            state = row["state"].strip().upper()
            name_key = row["name_key"].strip()
            raw_area = row.get("land_area_sqmi", "").strip()
            raw_source = row.get("source", GeocodeSource.GAZETTEER).strip()
            coords[(state, name_key)] = CityCoordinate(
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                land_area_sqmi=float(raw_area) if raw_area else None,
                source=raw_source or GeocodeSource.GAZETTEER,
            )
    return coords


def parse_fuel_csv(path: Path) -> ParseResult:
    rows_read = 0
    rows_dropped_non_us = 0
    rows_dropped_duplicate = 0
    rows_dropped_invalid_price = 0
    seen_rows: set[tuple[str, ...]] = set()
    grouped: dict[int, list[tuple[str, str, str, str, int, Decimal]]] = defaultdict(list)

    with path.open(newline="", encoding="utf-8-sig") as handle:
        for raw in csv.DictReader(handle):
            rows_read += 1
            state = collapse_whitespace(raw["State"]).upper()
            if state not in CONTIGUOUS_US_STATES:
                rows_dropped_non_us += 1
                continue

            opis_raw = collapse_whitespace(raw["OPIS Truckstop ID"])
            name = collapse_whitespace(raw["Truckstop Name"])
            address = collapse_whitespace(raw["Address"])
            city_name = collapse_whitespace(raw["City"])
            rack_raw = collapse_whitespace(raw["Rack ID"])
            price_raw = collapse_whitespace(raw["Retail Price"])

            fingerprint = (opis_raw, name, address, city_name, state, rack_raw, price_raw)
            if fingerprint in seen_rows:
                rows_dropped_duplicate += 1
                continue
            seen_rows.add(fingerprint)

            price = _parse_positive_price(price_raw)
            if price is None:
                rows_dropped_invalid_price += 1
                continue

            grouped[int(opis_raw)].append((name, address, city_name, state, int(rack_raw), price))

    stations: list[ParsedStation] = []
    for opis_id, entries in sorted(grouped.items()):
        first_name, first_address, first_city, first_state, first_rack, _ = entries[0]
        avg_price = (sum((entry[5] for entry in entries), Decimal(0)) / len(entries)).quantize(
            _PRICE_QUANT,
            rounding=ROUND_HALF_UP,
        )
        stations.append(
            ParsedStation(
                opis_id=opis_id,
                name=first_name,
                address=first_address,
                city_name=first_city,
                city_key=normalize_city_name(first_city),
                state=first_state,
                rack_id=first_rack,
                price=avg_price,
                price_observations=len(entries),
            )
        )

    return ParseResult(
        stations=tuple(stations),
        rows_read=rows_read,
        rows_dropped_non_us=rows_dropped_non_us,
        rows_dropped_duplicate=rows_dropped_duplicate,
        rows_dropped_invalid_price=rows_dropped_invalid_price,
    )


def _parse_positive_price(raw: str) -> Decimal | None:
    try:
        price = Decimal(raw)
    except InvalidOperation:
        return None
    if not price.is_finite() or price <= 0:
        return None
    return price


@transaction.atomic
def import_fuel_prices(csv_path: Path, coordinates_path: Path | None = None) -> ImportStats:
    parsed = parse_fuel_csv(csv_path)
    seed_coords = load_city_coordinates(coordinates_path) if coordinates_path else {}

    existing_cities = {(city.state, city.name_key): city for city in City.objects.all()}
    city_names: dict[tuple[str, str], str] = {}
    for station in parsed.stations:
        city_names.setdefault((station.state, station.city_key), station.city_name)

    cities_to_upsert: list[City] = []
    for (state, name_key), display_name in sorted(city_names.items()):
        existing = existing_cities.get((state, name_key))
        coord = seed_coords.get((state, name_key))
        if coord is not None:
            lat: float | None = coord.lat
            lng: float | None = coord.lng
            area: float | None = coord.land_area_sqmi
            source = coord.source
        elif existing is not None:
            lat = existing.lat
            lng = existing.lng
            area = existing.land_area_sqmi
            source = existing.geocode_source
        else:
            lat = lng = area = None
            source = ""

        cities_to_upsert.append(
            City(
                name=display_name,
                name_key=name_key,
                state=state,
                lat=lat,
                lng=lng,
                land_area_sqmi=area,
                geocode_source=source,
            )
        )

    if cities_to_upsert:
        City.objects.bulk_create(
            cities_to_upsert,
            update_conflicts=True,
            unique_fields=["state", "name_key"],
            update_fields=["name", "lat", "lng", "land_area_sqmi", "geocode_source"],
            batch_size=1000,
        )

    city_map = {(city.state, city.name_key): city for city in City.objects.all()}

    stops_to_upsert = [
        TruckStop(
            opis_id=station.opis_id,
            name=station.name,
            address=station.address,
            city=city_map[(station.state, station.city_key)],
            rack_id=station.rack_id,
            lat=city_map[(station.state, station.city_key)].lat,
            lng=city_map[(station.state, station.city_key)].lng,
            price=station.price,
            price_observations=station.price_observations,
        )
        for station in parsed.stations
    ]

    if stops_to_upsert:
        TruckStop.objects.bulk_create(
            stops_to_upsert,
            update_conflicts=True,
            unique_fields=["opis_id"],
            update_fields=[
                "name",
                "address",
                "city",
                "rack_id",
                "lat",
                "lng",
                "price",
                "price_observations",
            ],
            batch_size=1000,
        )

    seen_ids = [station.opis_id for station in parsed.stations]
    deleted_count, _ = TruckStop.objects.exclude(opis_id__in=seen_ids).delete()
    cities_geocoded = sum(
        1 for key in city_names if city_map[key].lat is not None and city_map[key].lng is not None
    )

    return ImportStats(
        rows_read=parsed.rows_read,
        rows_dropped_non_us=parsed.rows_dropped_non_us,
        rows_dropped_duplicate=parsed.rows_dropped_duplicate,
        rows_dropped_invalid_price=parsed.rows_dropped_invalid_price,
        cities_total=len(city_names),
        cities_geocoded=cities_geocoded,
        stations_upserted=len(stops_to_upsert),
        stations_deleted=deleted_count,
    )
