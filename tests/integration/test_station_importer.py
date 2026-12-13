from decimal import Decimal
from io import StringIO
from pathlib import Path

import httpx
import pytest
import respx
from django.core.management import call_command

from apps.stations.geocoder import geocode_cities
from apps.stations.importer import import_fuel_prices
from apps.stations.models import City, GeocodeSource, TruckStop

SAMPLE_CSV = """OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price
7,WOODSHED OF BIG CABIN,"I-44, EXIT 283",Big Cabin   ,OK,307,3.00733333
7,WOODSHED OF BIG CABIN,"I-44, EXIT 283",Big Cabin   ,OK,307,3.00733333
105,TA BRIDGEPORT,"I-75, EXIT 144-B",Bridgeport,MI,260,3.200
105,TA BRIDGEPORT CENTER,"I-75, EXIT 144-B",Bridgeport,MI,260,3.400
200,CANADIAN STOP,"HWY 401",Toronto,ON,999,3.500
201,ALASKA STOP,"HWY 1",Anchorage,AK,998,4.100
202,ZERO PRICE STOP,"I-10",Phoenix,AZ,900,0.000
203,NEG PRICE STOP,"I-10",Phoenix,AZ,900,-1.250
204,BAD PRICE STOP,"I-10",Phoenix,AZ,900,not-a-number
"""


@pytest.mark.django_db
def test_import_cleans_averages_and_is_idempotent(tmp_path: Path) -> None:
    csv_path = tmp_path / "fuel.csv"
    csv_path.write_text(SAMPLE_CSV, encoding="utf-8")
    coords_path = tmp_path / "coords.csv"
    coords_path.write_text(
        "state,name_key,lat,lng,land_area_sqmi,source\n"
        "OK,big cabin,36.541200,-95.221100,2.200,gazetteer\n",
        encoding="utf-8",
    )

    first = import_fuel_prices(csv_path, coords_path)
    assert first.rows_read == 9
    assert first.rows_dropped_non_us == 2
    assert first.rows_dropped_duplicate == 1
    assert first.rows_dropped_invalid_price == 3
    assert first.stations_upserted == 2
    assert first.cities_total == 2
    assert first.cities_geocoded == 1
    assert first.stations_deleted == 0

    big_cabin_stop = TruckStop.objects.select_related("city").get(opis_id=7)
    assert big_cabin_stop.city.name == "Big Cabin"
    assert big_cabin_stop.lat == pytest.approx(36.5412)
    assert big_cabin_stop.lng == pytest.approx(-95.2211)
    assert big_cabin_stop.city.land_area_sqmi == pytest.approx(2.2)
    assert big_cabin_stop.price == Decimal("3.007333")
    assert big_cabin_stop.price_observations == 1

    ta_stop = TruckStop.objects.get(opis_id=105)
    assert ta_stop.name == "TA BRIDGEPORT"
    assert ta_stop.price == Decimal("3.300000")
    assert ta_stop.price_observations == 2
    assert ta_stop.lat is None

    second = import_fuel_prices(csv_path, coords_path)
    assert second.stations_upserted == 2
    assert second.stations_deleted == 0
    assert TruckStop.objects.count() == 2
    assert City.objects.count() == 2


@pytest.mark.django_db
def test_import_removes_stale_stations_and_preserves_existing_city_coords(tmp_path: Path) -> None:
    full_csv = tmp_path / "full.csv"
    full_csv.write_text(SAMPLE_CSV, encoding="utf-8")
    coords_path = tmp_path / "coords.csv"
    coords_path.write_text(
        "state,name_key,lat,lng,land_area_sqmi,source\n"
        "OK,big cabin,36.541200,-95.221100,2.200,gazetteer\n",
        encoding="utf-8",
    )
    import_fuel_prices(full_csv, coords_path)

    reduced_csv = tmp_path / "reduced.csv"
    reduced_csv.write_text(
        "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
        '7,WOODSHED OF BIG CABIN,"I-44, EXIT 283",Big Cabin,OK,307,3.100\n',
        encoding="utf-8",
    )
    stats = import_fuel_prices(reduced_csv, coordinates_path=None)
    assert stats.stations_deleted == 1
    assert TruckStop.objects.count() == 1
    stop = TruckStop.objects.get(opis_id=7)
    assert stop.price == Decimal("3.100000")
    assert stop.lat == pytest.approx(36.5412)


@pytest.mark.django_db
def test_geocode_cities_uses_gazetteer_compact_and_nominatim(tmp_path: Path) -> None:
    csv_path = tmp_path / "fuel.csv"
    csv_path.write_text(
        "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
        '1,STOP A,"I-44",Big Cabin,OK,1,3.100\n'
        '2,STOP B,"I-20",Mc Calla,AL,2,3.200\n'
        '3,STOP C,"I-70",Breezewood,PA,3,3.300\n'
        '4,STOP D,"I-80",Nowhereville,WY,4,3.400\n',
        encoding="utf-8",
    )
    import_fuel_prices(csv_path, coordinates_path=None)

    gaz_path = tmp_path / "us_places.csv"
    gaz_path.write_text(
        "state,name,name_key,lat,lng,land_area_sqmi\n"
        "OK,Big Cabin,big cabin,36.541200,-95.221100,2.200\n"
        "AL,McCalla,mccalla,33.337600,-87.015600,32.500\n",
        encoding="utf-8",
    )
    out_csv = tmp_path / "city_coordinates.csv"

    with respx.mock(assert_all_called=True) as mock:
        mock.get("https://nominatim.openstreetmap.org/search").mock(
            side_effect=[
                httpx.Response(200, json=[{"lat": "39.9995", "lon": "-78.2392"}]),
                httpx.Response(200, json=[]),
                httpx.Response(200, json=[]),
            ]
        )
        with httpx.Client() as client:
            stats = geocode_cities(
                gazetteer_path=gaz_path,
                output_csv=out_csv,
                use_nominatim=True,
                client=client,
                sleep_fn=lambda _: None,
            )

    assert stats.matched_gazetteer == 2
    assert stats.matched_nominatim == 1
    assert stats.unmatched == 1
    assert stats.unmatched_cities == ("Nowhereville, WY",)

    assert TruckStop.objects.get(opis_id=1).lat == pytest.approx(36.5412)
    assert TruckStop.objects.get(opis_id=2).lat == pytest.approx(33.3376)
    breezewood_stop = TruckStop.objects.select_related("city").get(opis_id=3)
    assert breezewood_stop.lat == pytest.approx(39.9995)
    assert breezewood_stop.city.geocode_source == GeocodeSource.NOMINATIM
    assert TruckStop.objects.get(opis_id=4).lat is None

    written = out_csv.read_text(encoding="utf-8").splitlines()
    assert len(written) == 4  # header + 3 geocoded cities


@pytest.mark.django_db
def test_management_commands_import_and_geocode(tmp_path: Path) -> None:
    csv_path = tmp_path / "fuel.csv"
    csv_path.write_text(
        "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
        '1,STOP A,"I-44",Big Cabin,OK,1,3.100\n',
        encoding="utf-8",
    )
    gaz_path = tmp_path / "us_places.csv"
    gaz_path.write_text(
        "state,name,name_key,lat,lng,land_area_sqmi\n"
        "OK,Big Cabin,big cabin,36.541200,-95.221100,2.200\n",
        encoding="utf-8",
    )
    coords_path = tmp_path / "city_coordinates.csv"

    out = StringIO()
    call_command(
        "import_fuel_prices",
        str(csv_path),
        f"--coordinates={coords_path}",
        stdout=out,
    )
    assert "Imported 1 stations" in out.getvalue()

    geo_out = StringIO()
    call_command(
        "geocode_cities",
        f"--gazetteer={gaz_path}",
        f"--output={coords_path}",
        "--no-nominatim",
        stdout=geo_out,
    )
    assert "1 gazetteer" in geo_out.getvalue()
    assert coords_path.exists()
    assert TruckStop.objects.get(opis_id=1).lat == pytest.approx(36.5412)
