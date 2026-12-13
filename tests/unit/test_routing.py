import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from apps.core.geo import Coordinate
from apps.routing.cached import CachedGeocoder, CachedRouter
from apps.routing.chain import ChainGeocoder
from apps.routing.exceptions import (
    LocationNotFoundError,
    OutsideServiceAreaError,
    RouteNotFoundError,
    RoutingUnavailableError,
)
from apps.routing.gazetteer import CoordinateParserGeocoder, GazetteerGeocoder
from apps.routing.ors import (
    DEFAULT_ORS_BASE_URL,
    DEFAULT_PELIAS_URL,
    OrsGeocoder,
    OrsRouter,
)
from apps.routing.ports import GeocodeResult, Place, Route, RoutePreference, RouteResult

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "ors_chicago_dallas.json"
ORS_DIRECTIONS_URL = f"{DEFAULT_ORS_BASE_URL}/v2/directions/driving-hgv/geojson"


class _MemoryCache:
    def __init__(self) -> None:
        self._store: dict[str, Any] = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self._store.get(key, default)

    def set(self, key: str, value: Any, timeout: int | None = None) -> None:
        self._store[key] = value


def test_ors_router_parses_recorded_chicago_dallas_fixture() -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    start = Coordinate(41.8781, -87.6298)
    finish = Coordinate(32.7767, -96.7970)

    with respx.mock(assert_all_called=True) as mock:
        route_mock = mock.post(ORS_DIRECTIONS_URL).mock(
            return_value=httpx.Response(200, json=fixture)
        )
        router = OrsRouter(api_key="test-key", snap_radius_meters=2000.0)
        result = router.route(start, finish, RoutePreference.RECOMMENDED)

    body = json.loads(route_mock.calls[0].request.content)
    assert body["coordinates"] == [[-87.6298, 41.8781], [-96.797, 32.7767]]
    assert body["preference"] == "recommended"
    assert body["radiuses"] == [2000.0, 2000.0]

    assert result.external_calls == 1
    assert result.route.distance_miles == pytest.approx(968.3, abs=0.2)
    assert result.route.duration_seconds == pytest.approx(65696.3)
    assert len(result.route.points) == 137


def test_ors_router_retries_once_on_503_and_timeout() -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    start, finish = Coordinate(41.8781, -87.6298), Coordinate(32.7767, -96.7970)

    with respx.mock(assert_all_called=True) as mock:
        mock.post(ORS_DIRECTIONS_URL).mock(
            side_effect=[
                httpx.Response(503, text="busy"),
                httpx.Response(200, json=fixture),
            ]
        )
        result = OrsRouter(api_key="test-key").route(start, finish, RoutePreference.RECOMMENDED)
    assert result.external_calls == 1

    with respx.mock(assert_all_called=True) as mock:
        mock.post(ORS_DIRECTIONS_URL).mock(
            side_effect=[
                httpx.ReadTimeout("slow"),
                httpx.ReadTimeout("still slow"),
            ]
        )
        with pytest.raises(RoutingUnavailableError):
            OrsRouter(api_key="test-key").route(start, finish, RoutePreference.RECOMMENDED)


def test_ors_router_maps_429_and_6000km_errors_without_retrying() -> None:
    start, finish = Coordinate(41.8781, -87.6298), Coordinate(32.7767, -96.7970)

    with respx.mock(assert_all_called=True) as mock:
        rate_mock = mock.post(ORS_DIRECTIONS_URL).mock(
            return_value=httpx.Response(429, headers={"Retry-After": "45"})
        )
        with pytest.raises(RoutingUnavailableError) as exc_429:
            OrsRouter(api_key="test-key").route(start, finish, RoutePreference.RECOMMENDED)
    assert len(rate_mock.calls) == 1
    assert exc_429.value.retry_after_seconds == 45

    with respx.mock(assert_all_called=True) as mock:
        limit_mock = mock.post(ORS_DIRECTIONS_URL).mock(
            return_value=httpx.Response(
                400, json={"error": {"code": 2004, "message": "distance exceeds 6000000m"}}
            )
        )
        with pytest.raises(RouteNotFoundError, match="6,000 km"):
            OrsRouter(api_key="test-key").route(start, finish, RoutePreference.RECOMMENDED)
    assert len(limit_mock.calls) == 1


def test_cached_router_avoids_repeat_calls_for_same_trip() -> None:
    calls = 0

    class _FakeRouter:
        provider_name = "fake"

        def route(
            self, start: Coordinate, finish: Coordinate, preference: RoutePreference
        ) -> RouteResult:
            nonlocal calls
            calls += 1
            return RouteResult(Route((start, finish), 100.0, 3600.0), external_calls=1)

    cached = CachedRouter(_FakeRouter(), _MemoryCache())
    a, b = Coordinate(41.8781, -87.6298), Coordinate(32.7767, -96.7970)

    r1 = cached.route(a, b, RoutePreference.RECOMMENDED)
    r2 = cached.route(a, b, RoutePreference.RECOMMENDED)
    r3 = cached.route(a, b, RoutePreference.FASTEST)

    assert r1.external_calls == 1
    assert r2.external_calls == 0
    assert r3.external_calls == 1
    assert calls == 2


def test_chain_geocoder_local_zip_coords_polygon_and_pelias_fallback(tmp_path: Path) -> None:
    places_csv = tmp_path / "places.csv"
    places_csv.write_text(
        "state,name,name_key,lat,lng,land_area_sqmi\n"
        "IL,Chicago,chicago,41.878100,-87.629800,227.7\n"
        "AL,McCalla,mccalla,33.337600,-87.015600,32.5\n",
        encoding="utf-8",
    )
    zcta_csv = tmp_path / "zcta.csv"
    zcta_csv.write_text("zip,lat,lng\n60601,41.885300,-87.621900\n", encoding="utf-8")

    cache = _MemoryCache()
    pelias = CachedGeocoder(OrsGeocoder(api_key="test-key"), cache)
    chain = ChainGeocoder(
        [
            CoordinateParserGeocoder(),
            GazetteerGeocoder(places_csv, zcta_csv),
            pelias,
        ]
    )

    # Local city + compact fallback + ZIP + valid US coordinates -> 0 external calls
    chi = chain.resolve("Chicago, IL")
    assert chi.external_calls == 0
    assert chi.place.label == "Chicago, IL"

    mcc = chain.resolve("Mc Calla, AL")
    assert mcc.external_calls == 0
    assert mcc.place.label == "McCalla, AL"

    z = chain.resolve("60601")
    assert z.external_calls == 0
    assert z.place.label == "ZIP 60601"

    pt = chain.resolve("41.8781, -87.6298")
    assert pt.external_calls == 0

    # Non-contiguous US / Canadian city codes and Toronto coords rejected immediately
    with pytest.raises(OutsideServiceAreaError):
        chain.resolve("Toronto, ON")
    with pytest.raises(OutsideServiceAreaError):
        chain.resolve("Anchorage, AK")
    with pytest.raises(OutsideServiceAreaError):
        chain.resolve("43.6532,-79.3832")

    # Street address falls back to Pelias once, then hits cache on repeat
    pelias_payload = {
        "features": [
            {
                "properties": {"label": "1600 Amphitheatre Pkwy, Mountain View, CA, USA"},
                "geometry": {"coordinates": [-122.0835, 37.4231]},
            }
        ]
    }
    with respx.mock(assert_all_called=True) as mock:
        mock.get(DEFAULT_PELIAS_URL).mock(
            side_effect=[
                httpx.Response(200, json=pelias_payload),
                httpx.Response(200, json={"features": []}),
            ]
        )
        addr1 = chain.resolve("1600 Amphitheatre Pkwy, Mountain View, CA")
        addr2 = chain.resolve("1600 Amphitheatre Pkwy, Mountain View, CA")
        assert addr1.external_calls == 1
        assert addr2.external_calls == 0
        assert addr1.place.point == Coordinate(37.4231, -122.0835)

        with pytest.raises(LocationNotFoundError):
            chain.resolve("99999 Nonexistent St, Nowhere")


def test_cached_geocoder_caches_miss() -> None:
    calls = 0

    class _EmptyGeocoder:
        def geocode(self, query: str) -> GeocodeResult | None:
            nonlocal calls
            calls += 1
            return None

    cached = CachedGeocoder(_EmptyGeocoder(), _MemoryCache())
    assert cached.geocode("missing") is None
    assert cached.geocode("missing") is None
    assert calls == 1


def test_ors_router_missing_key_raises() -> None:
    with pytest.raises(RoutingUnavailableError):
        OrsRouter(api_key="").route(
            Coordinate(41.8, -87.6), Coordinate(32.7, -96.7), RoutePreference.RECOMMENDED
        )


def test_place_dataclass_defaults() -> None:
    p = Place("Chicago, IL", Coordinate(41.8, -87.6))
    assert p.from_local is True
