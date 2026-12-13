import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.planner.container import reset_container


@pytest.mark.django_db
def test_health_reports_ok_with_station_index_metadata() -> None:
    reset_container()
    response = APIClient().get(reverse("healthz"))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert isinstance(body["stations_indexed"], int)
    assert isinstance(body["data_checksum"], str)
    assert len(body["data_checksum"]) == 12
