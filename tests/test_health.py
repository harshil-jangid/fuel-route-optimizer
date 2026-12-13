import pytest
from django.urls import reverse
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_health_reports_ok() -> None:
    response = APIClient().get(reverse("healthz"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
