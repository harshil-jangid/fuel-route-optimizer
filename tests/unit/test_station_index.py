import math
import time
from decimal import Decimal

import pytest

from apps.core.geo import Coordinate
from apps.planner.domain import Station
from apps.stations.index import StationIndex


def _station(
    sid: int,
    lat: float,
    lng: float,
    price: str,
    *,
    city: str = "Town",
    state: str = "IL",
    city_radius_miles: float = 0.0,
) -> Station:
    return Station(
        id=sid,
        name=f"STOP #{sid}",
        address="I-80",
        city=city,
        state=state,
        point=Coordinate(lat=lat, lng=lng),
        price=Decimal(price),
        city_radius_miles=city_radius_miles,
    )


def test_corridor_match_mile_markers_and_cheapest_per_coord() -> None:
    # Straight west-east route along lat=40.0 from lng=-90.0 to lng=-88.0 (~106 mi)
    route = (Coordinate(40.0, -90.0), Coordinate(40.0, -88.0))
    # 1 deg lat ~= 69 mi -> 3 mi north ~= +0.0435 deg, 8 mi north ~= +0.116 deg
    near_cheap = _station(1, 40.0435, -89.0, "3.100")
    near_expensive_same_coord = _station(2, 40.0435, -89.0, "3.500")
    far_small_town = _station(3, 40.116, -89.0, "2.900", city_radius_miles=0.0)
    far_large_metro = _station(4, 40.116, -88.5, "3.050", city_radius_miles=6.0)

    index = StationIndex([near_cheap, near_expensive_same_coord, far_small_town, far_large_metro])
    assert index.total_stations == 4
    assert index.indexed_points == 3  # sid 1 & 2 share coordinate

    matches = index.along(route, distance_miles=120.0, corridor_miles=5.0)
    assert [m.station.id for m in matches] == [1, 4]
    assert matches[0].mile == pytest.approx(60.0, abs=1.0)
    assert matches[0].off_route_miles == pytest.approx(3.0, abs=0.2)
    assert matches[1].mile == pytest.approx(90.0, abs=1.0)
    assert matches[1].off_route_miles == pytest.approx(8.0, abs=0.3)


def test_identical_mile_markers_deduplicate_to_cheapest() -> None:
    route = (Coordinate(40.0, -90.0), Coordinate(40.0, -88.0))
    # One station 2 mi north, one 2 mi south at exact same longitude -> same route mile
    north_pricier = _station(10, 40.029, -89.0, "3.400")
    south_cheaper = _station(11, 39.971, -89.0, "3.100")

    index = StationIndex([north_pricier, south_cheaper])
    matches = index.along(route, distance_miles=100.0, corridor_miles=5.0)
    assert [m.station.id for m in matches] == [11]


def test_northern_border_longitude_padding_uses_cos_lat() -> None:
    # At lat=48.5, 1 deg lng ~= 45.7 mi. Put a station 4 miles east of a north-south route.
    route = (Coordinate(48.0, -100.0), Coordinate(49.0, -100.0))
    dlng_4mi = 4.0 / (69.0 * math.cos(math.radians(48.5)))
    east_station = _station(20, 48.5, -100.0 + dlng_4mi, "3.200")

    index = StationIndex([east_station])
    matches = index.along(route, distance_miles=69.0, corridor_miles=5.0, max_city_radius_miles=0.0)
    assert [m.station.id for m in matches] == [20]
    assert matches[0].off_route_miles == pytest.approx(4.0, abs=0.2)


def test_zero_length_route_and_empty_index_guards() -> None:
    s = _station(1, 40.0, -89.0, "3.000")
    index = StationIndex([s])
    assert index.along((Coordinate(40.0, -89.0), Coordinate(40.0, -89.0)), 0.0, 5.0) == ()
    assert index.along((Coordinate(40.0, -89.0), Coordinate(40.0, -89.0)), 10.0, 5.0) == ()
    route = (Coordinate(40.0, -90.0), Coordinate(40.0, -88.0))
    assert StationIndex([]).along(route, 100.0, 5.0) == ()


def test_checksum_changes_when_price_changes() -> None:
    idx1 = StationIndex([_station(1, 40.0, -89.0, "3.000")])
    idx2 = StationIndex([_station(1, 40.0, -89.0, "3.000")])
    idx3 = StationIndex([_station(1, 40.0, -89.0, "3.010")])
    assert idx1.checksum == idx2.checksum
    assert idx1.checksum != idx3.checksum


def test_coast_to_coast_match_under_40ms() -> None:
    # Synthetic 3,800-station grid across contiguous US + 2,800-mile coast-to-coast route
    stations = [
        _station(
            i + 1,
            lat=30.0 + (i % 18) * 1.0,
            lng=-120.0 + (i // 18) * 0.22,
            price="3.250",
            city_radius_miles=2.0,
        )
        for i in range(3800)
    ]
    index = StationIndex(stations)
    # 500-vertex coast-to-coast polyline (~2,800 mi)
    route = tuple(Coordinate(34.0 + 6.7 * (k / 499), -118.2 + 44.2 * (k / 499)) for k in range(500))

    t0 = time.perf_counter()
    matches = index.along(route, distance_miles=2800.0, corridor_miles=5.0)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(matches) > 0
    assert elapsed_ms < 40.0, f"StationIndex.along took {elapsed_ms:.1f} ms (budget < 40 ms)"
