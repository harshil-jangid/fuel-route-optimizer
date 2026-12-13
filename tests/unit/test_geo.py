import math

import pytest

from apps.core.geo import (
    Coordinate,
    chord_to_miles,
    city_radius_miles,
    densify_route,
    haversine_miles,
    is_in_contiguous_us,
    miles_to_chord,
    simplify_polyline,
)


def test_haversine_accuracy_on_known_us_city_pairs() -> None:
    chicago = Coordinate(41.8781, -87.6298)
    dallas = Coordinate(32.7767, -96.7970)
    nyc = Coordinate(40.7128, -74.0060)
    la = Coordinate(34.0522, -118.2437)

    # Known great-circle distances: Chicago-Dallas ~802.6 mi, NYC-LA ~2445.6 mi
    assert haversine_miles(chicago, dallas) == pytest.approx(802.6, rel=0.005)
    assert haversine_miles(nyc, la) == pytest.approx(2445.6, rel=0.005)
    assert haversine_miles(chicago, chicago) == pytest.approx(0.0, abs=1e-9)


def test_miles_and_chord_round_trip() -> None:
    for miles in (0.0, 0.5, 5.0, 15.0, 100.0):
        chord = miles_to_chord(miles)
        assert chord_to_miles(chord) == pytest.approx(miles, abs=1e-9)


def test_densify_route_enforces_max_step_miles() -> None:
    points = (Coordinate(40.0, -90.0), Coordinate(40.0, -89.0))  # ~53 mi east
    lats, lngs, cum = densify_route(points, max_step_miles=0.5)

    assert len(lats) == len(lngs) == len(cum)
    assert len(lats) > 100
    assert cum[0] == 0.0
    assert cum[-1] == pytest.approx(haversine_miles(points[0], points[1]), rel=1e-4)
    diffs = cum[1:] - cum[:-1]
    assert float(diffs.max()) <= 0.501


def test_densify_route_handles_empty_and_single_point() -> None:
    lats, lngs, cum = densify_route((), max_step_miles=0.5)
    assert len(lats) == len(lngs) == len(cum) == 0

    lats, lngs, cum = densify_route((Coordinate(40.0, -90.0),), max_step_miles=0.5)
    assert len(lats) == 1
    assert cum[0] == 0.0


def test_simplify_polyline_reduces_collinear_points_and_preserves_bend() -> None:
    # Collinear points along lat=40 with a sharp 2-mile bend in the middle
    straight_a = [Coordinate(40.0, -90.0 + i * 0.01) for i in range(50)]
    bend = [Coordinate(40.03, -89.5)]  # ~2.07 miles north
    straight_b = [Coordinate(40.0, -89.49 + i * 0.01) for i in range(50)]
    route = straight_a + bend + straight_b

    simplified = simplify_polyline(route, tolerance_miles=0.06)
    assert simplified[0] == route[0]
    assert simplified[-1] == route[-1]
    assert bend[0] in simplified
    assert len(simplified) < 10


def test_city_radius_miles() -> None:
    assert city_radius_miles(None, 10.0) == 0.0
    assert city_radius_miles(0.0, 10.0) == 0.0
    assert city_radius_miles(math.pi * 4.0, 10.0) == pytest.approx(2.0)
    # Phoenix (~518 sq mi -> radius ~12.84 mi) caps at max_radius_miles=10
    assert city_radius_miles(518.0, 10.0) == 10.0


@pytest.mark.parametrize(
    ("coord", "expected"),
    [
        (Coordinate(41.8781, -87.6298), True),  # Chicago, IL
        (Coordinate(40.7128, -74.0060), True),  # New York, NY
        (Coordinate(47.6062, -122.3321), True),  # Seattle, WA
        (Coordinate(25.7617, -80.1918), True),  # Miami, FL
        (Coordinate(32.7157, -117.1611), True),  # San Diego, CA
        (Coordinate(42.3314, -83.0458), True),  # Detroit, MI
        (Coordinate(43.6532, -79.3832), False),  # Toronto, ON (inside US bbox!)
        (Coordinate(42.3149, -83.0364), False),  # Windsor, ON
        (Coordinate(45.5017, -73.5673), False),  # Montreal, QC
        (Coordinate(49.2827, -123.1207), False),  # Vancouver, BC
        (Coordinate(32.5149, -117.0382), False),  # Tijuana, MX
        (Coordinate(61.2181, -149.9003), False),  # Anchorage, AK
        (Coordinate(21.3069, -157.8583), False),  # Honolulu, HI
    ],
)
def test_is_in_contiguous_us_polygon(coord: Coordinate, expected: bool) -> None:
    assert is_in_contiguous_us(coord) is expected
