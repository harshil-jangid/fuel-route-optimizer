import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
import respx
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core.money import compute_stop_cost
from apps.planner.container import reset_container
from apps.routing.ors import DEFAULT_ORS_BASE_URL, DEFAULT_PELIAS_URL
from apps.stations.models import City, GeocodeSource, TruckStop

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "ors_chicago_dallas.json"
ORS_DIRECTIONS_URL = f"{DEFAULT_ORS_BASE_URL}/v2/directions/driving-hgv/geojson"


@pytest.fixture
def seeded_corridor_db(db: None) -> None:
    cache.clear()
    reset_container()

    # Seed 5 stations placed directly along the recorded Chicago -> Dallas route geometry
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    coords = fixture["features"][0]["geometry"]["coordinates"]
    picks = [
        (1001, "START STOP", "I-55, EXIT 10", "Bolingbrook", "IL", 2, Decimal("3.200000")),
        (1002, "BLOOMINGTON STOP", "I-55, EXIT 160", "Bloomington", "IL", 22, Decimal("3.050000")),
        (1003, "ROLLA STOP", "I-44, EXIT 184", "Rolla", "MO", 55, Decimal("2.890000")),
        (1004, "JOPLIN STOP", "I-44, EXIT 6", "Joplin", "MO", 85, Decimal("2.950000")),
        (1005, "BIG CABIN STOP", "I-44, EXIT 283", "Big Cabin", "OK", 100, Decimal("2.800000")),
    ]
    for opis_id, name, addr, city_name, state, coord_idx, price in picks:
        lng, lat = coords[coord_idx]
        city = City.objects.create(
            name=city_name,
            name_key=city_name.lower(),
            state=state,
            lat=lat,
            lng=lng,
            land_area_sqmi=10.0,
            geocode_source=GeocodeSource.GAZETTEER,
        )
        TruckStop.objects.create(
            opis_id=opis_id,
            name=name,
            address=addr,
            city=city,
            rack_id=100,
            lat=lat,
            lng=lng,
            price=price,
        )


def test_route_plan_cold_cache_hit_and_strategy_switch_zero_extra_ors_calls(
    seeded_corridor_db: None,
) -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    client = APIClient()
    url = reverse("route-plan")

    with respx.mock(assert_all_called=True) as mock:
        ors_route = mock.post(ORS_DIRECTIONS_URL).mock(
            return_value=httpx.Response(200, json=fixture)
        )

        # 1. Cold miss: makes exactly 1 ORS call
        r1 = client.get(url, {"start": "Chicago, IL", "finish": "Dallas, TX"})
        assert r1.status_code == 200
        assert r1["X-Cache"] == "MISS"
        body1 = r1.json()
        assert body1["meta"]["cache"] == "miss"
        assert body1["meta"]["routing_calls"] == 1
        assert body1["meta"]["geocoding_calls"] == 0
        assert body1["meta"]["strategy"] == "cheapest"
        assert body1["meta"]["route_preference"] == "recommended"
        assert body1["summary"]["stops_count"] >= 2
        assert Decimal(body1["summary"]["total_fuel_cost"]) > Decimal("0")
        assert body1["geojson"]["type"] == "FeatureCollection"
        assert len(body1["geojson"]["features"]) == 3 + len(body1["fuel_stops"])
        assert "/api/v1/route-plan/map?" in body1["map_url"]

        # Verify every stop reconciles gallons * price_per_gallon == cost
        stop_sum = Decimal("0.00")
        for stop in body1["fuel_stops"]:
            expected = compute_stop_cost(
                Decimal(stop["gallons"]), Decimal(stop["price_per_gallon"])
            )
            assert Decimal(stop["cost"]) == expected
            stop_sum += expected
        assert Decimal(body1["summary"]["total_fuel_cost"]) == stop_sum

        # 2. Repeat exact same request -> plan cache HIT, 0 routing calls
        r2 = client.get(url, {"start": "Chicago, IL", "finish": "Dallas, TX"})
        assert r2.status_code == 200
        assert r2["X-Cache"] == "HIT"
        assert r2.json()["meta"]["cache"] == "hit"
        assert r2.json()["meta"]["routing_calls"] == 0

        # 3. Switch strategy -> plan cache MISS, route cache HIT (0 extra ORS calls!)
        r3 = client.get(
            url,
            {"start": "Chicago, IL", "finish": "Dallas, TX", "strategy": "fewest-stops"},
        )
        assert r3.status_code == 200
        assert r3["X-Cache"] == "MISS"
        body3 = r3.json()
        assert body3["meta"]["strategy"] == "fewest-stops"
        assert body3["meta"]["routing_calls"] == 0
        assert body3["summary"]["stops_count"] <= body1["summary"]["stops_count"]
        assert "strategy=fewest-stops" in body3["map_url"]

        assert len(ors_route.calls) == 1


def test_zero_mile_identical_start_and_finish_makes_zero_ors_calls(
    seeded_corridor_db: None,
) -> None:
    client = APIClient()
    with respx.mock(assert_all_called=False) as mock:
        ors_route = mock.post(ORS_DIRECTIONS_URL).mock(return_value=httpx.Response(500))
        resp = client.get(reverse("route-plan"), {"start": "Chicago, IL", "finish": "Chicago, IL"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["route"]["distance_miles"] == 0.0
    assert body["fuel_stops"] == []
    assert body["summary"]["total_fuel_cost"] == "0.00"
    assert body["meta"]["routing_calls"] == 0
    assert len(ors_route.calls) == 0


def test_error_responses_follow_rfc_9457_problem_json(seeded_corridor_db: None) -> None:
    client = APIClient()
    url = reverse("route-plan")

    # 400 invalid-request (missing finish)
    r_missing = client.get(url, {"start": "Chicago, IL"})
    assert r_missing.status_code == 400
    assert r_missing["Content-Type"].startswith("application/problem+json")
    assert r_missing.json()["type"] == "/problems/invalid-request"

    # 400 unknown-strategy
    r_strat = client.get(
        url, {"start": "Chicago, IL", "finish": "Dallas, TX", "strategy": "unknown"}
    )
    assert r_strat.status_code == 400
    assert r_strat["Content-Type"].startswith("application/problem+json")
    assert r_strat.json()["type"] == "/problems/unknown-strategy"
    assert r_strat.json()["valid_strategies"] == ["cheapest", "cheapest-exact", "fewest-stops"]

    # 422 outside-service-area for both "Toronto, ON" and Toronto lat/lng coordinates
    for toronto in ("Toronto, ON", "43.6532,-79.3832"):
        r_tor = client.get(url, {"start": toronto, "finish": "Chicago, IL"})
        assert r_tor.status_code == 422
        assert r_tor["Content-Type"].startswith("application/problem+json")
        assert r_tor.json()["type"] == "/problems/outside-service-area"

    # 422 location-not-found
    with respx.mock(assert_all_called=True) as mock:
        mock.get(DEFAULT_PELIAS_URL).mock(return_value=httpx.Response(200, json={"features": []}))
        r_404 = client.get(url, {"start": "99999 Nonexistent Rd", "finish": "Chicago, IL"})
    assert r_404.status_code == 422
    assert r_404.json()["type"] == "/problems/location-not-found"

    # 503 routing-unavailable with Retry-After
    with respx.mock(assert_all_called=True) as mock:
        mock.post(ORS_DIRECTIONS_URL).mock(
            return_value=httpx.Response(429, headers={"Retry-After": "30"})
        )
        r_503 = client.get(url, {"start": "New York, NY", "finish": "Boston, MA"})
    assert r_503.status_code == 503
    assert r_503["Retry-After"] == "30"
    assert r_503.json()["type"] == "/problems/routing-unavailable"
    assert r_503.json()["retry_after_seconds"] == 30


@pytest.mark.django_db
def test_no_feasible_plan_returns_422_with_gap_and_reason() -> None:
    cache.clear()
    reset_container()
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    client = APIClient()

    # Empty DB -> no station near start
    with respx.mock(assert_all_called=True) as mock:
        mock.post(ORS_DIRECTIONS_URL).mock(return_value=httpx.Response(200, json=fixture))
        resp = client.get(reverse("route-plan"), {"start": "Chicago, IL", "finish": "Dallas, TX"})

    assert resp.status_code == 422
    assert resp["Content-Type"].startswith("application/problem+json")
    body = resp.json()
    assert body["type"] == "/problems/no-feasible-plan"
    assert body["reason"] == "no_station_near_start"
    assert body["gap_start_mile"] == 0.0
    assert body["gap_end_mile"] > 0.0
