import json
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pytest
import respx
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.planner.container import reset_container
from apps.routing.ors import DEFAULT_ORS_BASE_URL
from apps.stations.models import City, GeocodeSource, TruckStop

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "ors_chicago_dallas.json"
ORS_DIRECTIONS_URL = f"{DEFAULT_ORS_BASE_URL}/v2/directions/driving-hgv/geojson"


@pytest.fixture
def seeded_map_db(db: None) -> None:
    cache.clear()
    reset_container()
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    coords = fixture["features"][0]["geometry"]["coordinates"]
    for opis_id, name, city_name, state, idx, price in (
        (2001, "START STOP", "Bolingbrook", "IL", 2, Decimal("3.150000")),
        (2002, "MID STOP", "Rolla", "MO", 55, Decimal("2.890000")),
        (2003, "LATE STOP", "Big Cabin", "OK", 100, Decimal("2.800000")),
    ):
        lng, lat = coords[idx]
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
            address="I-44, EXIT 10",
            city=city,
            rack_id=100,
            lat=lat,
            lng=lng,
            price=price,
        )


def test_map_page_reads_cached_plan_with_zero_extra_routing_calls(seeded_map_db: None) -> None:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    client = APIClient()

    with respx.mock(assert_all_called=True) as mock:
        ors_route = mock.post(ORS_DIRECTIONS_URL).mock(
            return_value=httpx.Response(200, json=fixture)
        )
        api_resp = client.get(
            reverse("route-plan"), {"start": "Chicago, IL", "finish": "Dallas, TX"}
        )
        assert api_resp.status_code == 200
        map_url = api_resp.json()["map_url"]
        parsed = urlparse(map_url)
        map_path = f"{parsed.path}?{parsed.query}"

        map_resp = client.get(map_path)
        assert map_resp.status_code == 200
        assert map_resp["Content-Type"].startswith("text/html")
        assert map_resp["X-Cache"] == "HIT"
        html = map_resp.content.decode("utf-8")
        assert '<script id="route-plan-data" type="application/json">' in html
        assert "server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map" in html
        assert "FeatureCollection" in html
        assert "Chicago, IL" in html
        assert "Dallas, TX" in html
        assert len(ors_route.calls) == 1


def test_map_page_returns_problem_json_on_invalid_input(seeded_map_db: None) -> None:
    client = APIClient()
    resp = client.get(reverse("route-plan-map"), {"start": "Toronto, ON", "finish": "Chicago, IL"})
    assert resp.status_code == 422
    assert resp["Content-Type"].startswith("application/problem+json")
    assert resp.json()["type"] == "/problems/outside-service-area"
