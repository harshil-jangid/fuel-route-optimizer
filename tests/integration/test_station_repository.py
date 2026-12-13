from decimal import Decimal

import pytest

from apps.stations.index import StationIndex
from apps.stations.models import City, GeocodeSource, TruckStop
from apps.stations.repository import StationRepository


@pytest.mark.django_db
def test_repository_loads_geocoded_stations_with_city_radius() -> None:
    phoenix = City.objects.create(
        name="Phoenix",
        name_key="phoenix",
        state="AZ",
        lat=33.5722,
        lng=-112.0891,
        land_area_sqmi=518.0,
        geocode_source=GeocodeSource.GAZETTEER,
    )
    unplaced = City.objects.create(name="Ghost", name_key="ghost", state="NV")

    # Station at city centroid gets capped city radius (10 mi)
    TruckStop.objects.create(
        opis_id=10,
        name="CITY CENTROID STOP",
        address="I-10",
        city=phoenix,
        rack_id=1,
        lat=33.5722,
        lng=-112.0891,
        price=Decimal("3.200000"),
    )
    # Station with independent exit coordinates gets 0 city radius
    TruckStop.objects.create(
        opis_id=11,
        name="EXACT EXIT STOP",
        address="I-10, EXIT 145",
        city=phoenix,
        rack_id=1,
        lat=33.4600,
        lng=-112.0700,
        price=Decimal("3.100000"),
    )
    # Ungeocoded station excluded
    TruckStop.objects.create(
        opis_id=12,
        name="UNPLACED STOP",
        address="US-50",
        city=unplaced,
        rack_id=2,
        lat=None,
        lng=None,
        price=Decimal("3.000000"),
    )

    stations = StationRepository(max_city_radius_miles=10.0).load_geocoded()
    assert [s.id for s in stations] == [10, 11]
    assert stations[0].city_radius_miles == 10.0
    assert stations[1].city_radius_miles == 0.0

    index = StationIndex(stations)
    assert index.total_stations == 2
    assert index.indexed_points == 2
