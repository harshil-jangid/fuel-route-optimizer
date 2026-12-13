import csv
import re
from pathlib import Path

from apps.core.geo import Coordinate
from apps.core.text import (
    CONTIGUOUS_US_STATES,
    collapse_whitespace,
    compact_city_key,
    normalize_city_name,
)
from apps.routing.exceptions import OutsideServiceAreaError
from apps.routing.ports import GeocodeResult, Place

_LAT_LNG_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*$")
_ZIP_RE = re.compile(r"^\s*(\d{5})(?:-\d{4})?\s*$")
_CITY_STATE_RE = re.compile(
    r"^\s*(.+?)\s*,\s*([A-Za-z]{2})(?:\s*,\s*(?:US|USA|United States|CA|Canada|MX|Mexico))?\s*$",
    re.IGNORECASE,
)
_NON_CONTIGUOUS_CODES = frozenset(
    {
        "AK",
        "HI",
        "PR",
        "VI",
        "GU",
        "AS",
        "MP",
        "AB",
        "BC",
        "MB",
        "NB",
        "NL",
        "NS",
        "NT",
        "NU",
        "ON",
        "PE",
        "QC",
        "SK",
        "YT",
    }
)


class CoordinateParserGeocoder:
    def geocode(self, query: str) -> GeocodeResult | None:
        match = _LAT_LNG_RE.match(query)
        if not match:
            return None
        lat = float(match.group(1))
        lng = float(match.group(2))
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            return None
        place = Place(
            label=f"{lat:.4f}, {lng:.4f}",
            point=Coordinate(lat=lat, lng=lng),
            from_local=False,
        )
        return GeocodeResult(place=place, external_calls=0)


class GazetteerGeocoder:
    def __init__(
        self,
        places_path: Path,
        zcta_path: Path | None = None,
    ) -> None:
        self._exact: dict[tuple[str, str], Place] = {}
        self._compact: dict[tuple[str, str], Place] = {}
        self._zips: dict[str, Place] = {}
        self._load_places(places_path)
        if zcta_path is not None and zcta_path.exists():
            self._load_zcta(zcta_path)

    def _load_places(self, path: Path) -> None:
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                state = row["state"].strip().upper()
                name = row["name"].strip()
                name_key = row["name_key"].strip()
                place = Place(
                    label=f"{name}, {state}",
                    point=Coordinate(lat=float(row["lat"]), lng=float(row["lng"])),
                    from_local=True,
                )
                self._exact[(state, name_key)] = place
                ckey = compact_city_key(name_key)
                self._compact.setdefault((state, ckey), place)

    def _load_zcta(self, path: Path) -> None:
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                code = row["zip"].strip()
                self._zips[code] = Place(
                    label=f"ZIP {code}",
                    point=Coordinate(lat=float(row["lat"]), lng=float(row["lng"])),
                    from_local=True,
                )

    def geocode(self, query: str) -> GeocodeResult | None:
        zip_match = _ZIP_RE.match(query)
        if zip_match:
            place = self._zips.get(zip_match.group(1))
            return GeocodeResult(place=place, external_calls=0) if place else None

        city_match = _CITY_STATE_RE.match(query)
        if not city_match:
            return None

        city_raw = collapse_whitespace(city_match.group(1))
        state = city_match.group(2).upper()
        if state in _NON_CONTIGUOUS_CODES:
            raise OutsideServiceAreaError(query)
        if state not in CONTIGUOUS_US_STATES:
            return None

        name_key = normalize_city_name(city_raw)
        place = self._exact.get((state, name_key)) or self._compact.get(
            (state, compact_city_key(name_key))
        )
        return GeocodeResult(place=place, external_calls=0) if place else None
