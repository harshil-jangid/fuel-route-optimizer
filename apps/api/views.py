from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.errors import PROBLEM_CONTENT_TYPE
from apps.api.serializers import (
    RoutePlanQuerySerializer,
    build_geojson_feature_collection,
    serialize_route_plan,
)
from apps.planner.container import get_route_plan_service, get_station_index
from apps.planner.domain import Vehicle
from apps.planner.service import PlanRequest
from apps.planner.strategies.base import StrategyOptions
from apps.routing.ports import RoutePreference


def parse_plan_request(request: Request) -> tuple[PlanRequest, dict[str, Any]]:
    serializer = RoutePlanQuerySerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    data: dict[str, Any] = serializer.validated_data
    vehicle = Vehicle(
        mpg=float(settings.VEHICLE_MPG),
        range_miles=float(settings.VEHICLE_RANGE_MILES),
    )
    plan_request = PlanRequest(
        start=data["start"],
        finish=data["finish"],
        vehicle=vehicle,
        start_gallons=float(data["start_fuel_gallons"]),
        strategy=data["strategy"],
        options=StrategyOptions(stop_penalty=data["stop_penalty"]),
        route_preference=RoutePreference(data["route"]),
    )
    return plan_request, data


def build_map_url(request: Request, validated: dict[str, Any]) -> str:
    params: dict[str, str] = {
        "start": str(validated["start"]),
        "finish": str(validated["finish"]),
    }
    if validated["strategy"] != "cheapest":
        params["strategy"] = str(validated["strategy"])
    if validated["route"] != RoutePreference.RECOMMENDED.value:
        params["route"] = str(validated["route"])
    if validated["stop_penalty"] > 0:
        params["stop_penalty"] = f"{validated['stop_penalty']:.2f}"
    if validated["start_fuel_gallons"] > 0:
        params["start_fuel_gallons"] = f"{validated['start_fuel_gallons']:g}"

    base_url = request.build_absolute_uri(reverse("route-plan-map"))
    return f"{base_url}?{urlencode(params)}"


class RoutePlanView(APIView):
    def get(self, request: Request) -> Response:
        plan_request, validated = parse_plan_request(request)
        result = get_route_plan_service().plan(plan_request)
        payload = serialize_route_plan(result, map_url=build_map_url(request, validated))
        headers = {"X-Cache": "HIT" if result.cache_hit else "MISS"}
        return Response(payload, status=status.HTTP_200_OK, headers=headers)


class RoutePlanMapView(APIView):
    def get(self, request: Request) -> HttpResponse:
        plan_request, _ = parse_plan_request(request)
        result = get_route_plan_service().plan(plan_request)
        plan = result.plan
        geojson = build_geojson_feature_collection(plan)
        payload = serialize_route_plan(result, map_url=request.build_absolute_uri())
        response = render(
            request,
            "api/map.html",
            {
                "plan": payload,
                "geojson": geojson,
            },
        )
        response["X-Cache"] = "HIT" if result.cache_hit else "MISS"
        return response


class HealthView(APIView):
    throttle_classes = ()

    def get(self, request: Request) -> Response:
        try:
            connection.ensure_connection()
            index = get_station_index()
        except DatabaseError as exc:
            return Response(
                {
                    "type": "/problems/service-unavailable",
                    "title": "Database unavailable",
                    "status": status.HTTP_503_SERVICE_UNAVAILABLE,
                    "detail": str(exc),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
                content_type=PROBLEM_CONTENT_TYPE,
            )
        return Response(
            {
                "status": "ok",
                "stations_indexed": index.total_stations,
                "data_checksum": index.checksum,
            }
        )
