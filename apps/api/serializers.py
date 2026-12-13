from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.core.money import quantize_price
from apps.planner.service import PlanResult, RoutePlan
from apps.routing.ports import RoutePreference


class RoutePlanQuerySerializer(serializers.Serializer[dict[str, Any]]):
    start = serializers.CharField(min_length=2, max_length=200, trim_whitespace=True)
    finish = serializers.CharField(min_length=2, max_length=200, trim_whitespace=True)
    strategy = serializers.CharField(default="cheapest", max_length=64, trim_whitespace=True)
    route = serializers.ChoiceField(
        choices=[pref.value for pref in RoutePreference],
        default=RoutePreference.RECOMMENDED.value,
    )
    stop_penalty = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0"),
        default=Decimal("0"),
    )
    start_fuel_gallons = serializers.FloatField(
        min_value=0.0,
        max_value=50.0,
        default=0.0,
    )


def build_geojson_feature_collection(plan: RoutePlan) -> dict[str, Any]:
    line_coords = [[round(pt.lng, 5), round(pt.lat, 5)] for pt in plan.route.points]
    features: list[dict[str, Any]] = [
        {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": line_coords},
            "properties": {
                "kind": "route",
                "distance_miles": round(plan.route.distance_miles, 1),
                "duration_hours": round(plan.route.duration_seconds / 3600.0, 2),
            },
        },
        {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [round(plan.start.point.lng, 5), round(plan.start.point.lat, 5)],
            },
            "properties": {"kind": "start", "label": plan.start.label},
        },
    ]

    for seq, stop in enumerate(plan.fuel_plan.stops, start=1):
        st = stop.stop.station
        price_str = f"{quantize_price(st.price):.3f}"
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(st.point.lng, 5), round(st.point.lat, 5)],
                },
                "properties": {
                    "kind": "fuel_stop",
                    "sequence": seq,
                    "truck_stop_id": st.id,
                    "name": st.name,
                    "address": st.address,
                    "city": st.city,
                    "state": st.state,
                    "mile_marker": round(stop.stop.mile, 1),
                    "off_route_miles": round(stop.stop.off_route_miles, 1),
                    "price_per_gallon": price_str,
                    "gallons": f"{stop.gallons:.3f}",
                    "cost": f"{stop.cost:.2f}",
                },
            }
        )

    features.append(
        {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [round(plan.finish.point.lng, 5), round(plan.finish.point.lat, 5)],
            },
            "properties": {"kind": "finish", "label": plan.finish.label},
        }
    )

    return {"type": "FeatureCollection", "features": features}


def serialize_route_plan(result: PlanResult, *, map_url: str) -> dict[str, Any]:
    plan = result.plan
    line_coords = [[round(pt.lng, 5), round(pt.lat, 5)] for pt in plan.route.points]
    fuel_stops = [
        {
            "sequence": seq,
            "truck_stop_id": stop.stop.station.id,
            "name": stop.stop.station.name,
            "address": stop.stop.station.address,
            "city": stop.stop.station.city,
            "state": stop.stop.station.state,
            "point": {
                "lat": round(stop.stop.station.point.lat, 5),
                "lng": round(stop.stop.station.point.lng, 5),
            },
            "mile_marker": round(stop.stop.mile, 1),
            "off_route_miles": round(stop.stop.off_route_miles, 1),
            "price_per_gallon": f"{quantize_price(stop.stop.station.price):.3f}",
            "gallons": f"{stop.gallons:.3f}",
            "cost": f"{stop.cost:.2f}",
        }
        for seq, stop in enumerate(plan.fuel_plan.stops, start=1)
    ]

    return {
        "start": {
            "query": plan.start_query,
            "label": plan.start.label,
            "point": {
                "lat": round(plan.start.point.lat, 5),
                "lng": round(plan.start.point.lng, 5),
            },
        },
        "finish": {
            "query": plan.finish_query,
            "label": plan.finish.label,
            "point": {
                "lat": round(plan.finish.point.lat, 5),
                "lng": round(plan.finish.point.lng, 5),
            },
        },
        "route": {
            "distance_miles": round(plan.route.distance_miles, 1),
            "duration_hours": round(plan.route.duration_seconds / 3600.0, 2),
            "geometry": {
                "type": "LineString",
                "coordinates": line_coords,
            },
        },
        "geojson": build_geojson_feature_collection(plan),
        "fuel_stops": fuel_stops,
        "summary": {
            "total_fuel_cost": f"{plan.fuel_plan.total_cost:.2f}",
            "gallons_bought": f"{plan.fuel_plan.gallons_bought:.3f}",
            "gallons_used": f"{plan.fuel_plan.gallons_used:.3f}",
            "stops_count": len(fuel_stops),
            "mpg": plan.vehicle.mpg,
            "range_miles": plan.vehicle.range_miles,
            "start_fuel_gallons": plan.start_gallons,
        },
        "map_url": map_url,
        "meta": {
            "cache": "hit" if result.cache_hit else "miss",
            "routing_calls": result.routing_calls,
            "geocoding_calls": result.geocoding_calls,
            "routing_provider": plan.routing_provider,
            "strategy": plan.strategy,
            "route_preference": plan.route_preference.value,
            "data_checksum": plan.data_checksum,
            "took_ms": result.took_ms,
        },
    }
