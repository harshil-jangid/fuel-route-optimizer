from django.urls import path

from apps.api.views import HealthView, RoutePlanView

urlpatterns = [
    path("healthz", HealthView.as_view(), name="healthz"),
    path("api/v1/route-plan", RoutePlanView.as_view(), name="route-plan"),
]
