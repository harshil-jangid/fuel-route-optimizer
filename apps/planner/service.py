import hashlib
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from apps.core.geo import Coordinate, simplify_polyline
from apps.planner.domain import FuelPlan, StationOnRoute, Vehicle
from apps.planner.strategies.base import FuelProblem, StrategyOptions
from apps.planner.strategies.registry import build_strategy
from apps.routing.ports import (
    CacheBackend,
    GeocodeResult,
    Place,
    Route,
    RoutePreference,
    Router,
)

logger = logging.getLogger(__name__)


class PlaceResolver(Protocol):
    def resolve(self, query: str) -> GeocodeResult: ...


class StationMatcher(Protocol):
    checksum: str
    total_stations: int

    def along(
        self,
        points: Sequence[Coordinate],
        distance_miles: float,
        corridor_miles: float,
        *,
        densify_step_miles: float = 0.5,
        max_city_radius_miles: float = 10.0,
    ) -> tuple[StationOnRoute, ...]: ...


@dataclass(frozen=True, slots=True)
class PlannerSettings:
    routing_profile: str = "driving-hgv"
    corridor_miles: float = 5.0
    max_city_radius_miles: float = 10.0
    densify_step_miles: float = 0.5
    geometry_simplify_tolerance_miles: float = 0.06
    start_fill_window_miles: float = 50.0
    plan_cache_ttl_seconds: int = 86400


@dataclass(frozen=True, slots=True)
class PlanRequest:
    start: str
    finish: str
    vehicle: Vehicle
    start_gallons: float = 0.0
    strategy: str = "cheapest"
    options: StrategyOptions = field(default_factory=StrategyOptions)
    route_preference: RoutePreference = RoutePreference.RECOMMENDED


@dataclass(frozen=True, slots=True)
class RoutePlan:
    start_query: str
    start: Place
    finish_query: str
    finish: Place
    route: Route
    strategy: str
    route_preference: RoutePreference
    vehicle: Vehicle
    start_gallons: float
    fuel_plan: FuelPlan
    routing_provider: str
    data_checksum: str


@dataclass(frozen=True, slots=True)
class PlanResult:
    plan: RoutePlan
    cache_hit: bool
    routing_calls: int
    geocoding_calls: int
    took_ms: int


class RoutePlanService:
    def __init__(
        self,
        *,
        router: Router,
        resolver: PlaceResolver,
        station_index: StationMatcher,
        cache: CacheBackend,
        settings: PlannerSettings | None = None,
    ) -> None:
        self._router = router
        self._resolver = resolver
        self._index = station_index
        self._cache = cache
        self._settings = settings or PlannerSettings()

    def plan(self, request: PlanRequest) -> PlanResult:
        started_at = time.perf_counter()
        strategy = build_strategy(request.strategy, request.options)

        start_res = self._resolver.resolve(request.start)
        finish_res = self._resolver.resolve(request.finish)
        geo_calls = start_res.external_calls + finish_res.external_calls

        if start_res.place.point == finish_res.place.point:
            zero_plan = RoutePlan(
                start_query=request.start,
                start=start_res.place,
                finish_query=request.finish,
                finish=finish_res.place,
                route=Route(
                    points=(start_res.place.point, finish_res.place.point),
                    distance_miles=0.0,
                    duration_seconds=0.0,
                ),
                strategy=strategy.name,
                route_preference=request.route_preference,
                vehicle=request.vehicle,
                start_gallons=request.start_gallons,
                fuel_plan=FuelPlan(
                    stops=(),
                    gallons_bought=Decimal("0.000"),
                    gallons_used=Decimal("0.000"),
                    total_cost=Decimal("0.00"),
                ),
                routing_provider=self._router.provider_name,
                data_checksum=self._index.checksum,
            )
            took_ms = _elapsed_ms(started_at)
            _log_request(zero_plan, candidates=0, cache_hit=False, routing_calls=0, took_ms=took_ms)
            return PlanResult(
                plan=zero_plan,
                cache_hit=False,
                routing_calls=0,
                geocoding_calls=geo_calls,
                took_ms=took_ms,
            )

        key = self._cache_key(start_res.place.point, finish_res.place.point, request)
        cached = self._cache.get(key)
        if isinstance(cached, RoutePlan):
            took_ms = _elapsed_ms(started_at)
            # Keep caller's exact input query strings in response even on cache hit.
            plan_with_queries = RoutePlan(
                start_query=request.start,
                start=cached.start,
                finish_query=request.finish,
                finish=cached.finish,
                route=cached.route,
                strategy=cached.strategy,
                route_preference=cached.route_preference,
                vehicle=cached.vehicle,
                start_gallons=cached.start_gallons,
                fuel_plan=cached.fuel_plan,
                routing_provider=cached.routing_provider,
                data_checksum=cached.data_checksum,
            )
            _log_request(
                plan_with_queries,
                candidates=0,
                cache_hit=True,
                routing_calls=0,
                took_ms=took_ms,
            )
            return PlanResult(
                plan=plan_with_queries,
                cache_hit=True,
                routing_calls=0,
                geocoding_calls=geo_calls,
                took_ms=took_ms,
            )

        route_res = self._router.route(
            start_res.place.point,
            finish_res.place.point,
            request.route_preference,
        )
        raw_route = route_res.route
        candidates = self._index.along(
            raw_route.points,
            raw_route.distance_miles,
            self._settings.corridor_miles,
            densify_step_miles=self._settings.densify_step_miles,
            max_city_radius_miles=self._settings.max_city_radius_miles,
        )
        problem = FuelProblem(
            stations=candidates,
            distance_miles=raw_route.distance_miles,
            vehicle=request.vehicle,
            start_gallons=request.start_gallons,
            start_fill_window_miles=self._settings.start_fill_window_miles,
        )
        fuel_plan = strategy.plan(problem)
        simplified_points = simplify_polyline(
            raw_route.points,
            self._settings.geometry_simplify_tolerance_miles,
        )
        output_route = Route(
            points=simplified_points,
            distance_miles=raw_route.distance_miles,
            duration_seconds=raw_route.duration_seconds,
        )
        plan = RoutePlan(
            start_query=request.start,
            start=start_res.place,
            finish_query=request.finish,
            finish=finish_res.place,
            route=output_route,
            strategy=strategy.name,
            route_preference=request.route_preference,
            vehicle=request.vehicle,
            start_gallons=request.start_gallons,
            fuel_plan=fuel_plan,
            routing_provider=self._router.provider_name,
            data_checksum=self._index.checksum,
        )
        self._cache.set(key, plan, self._settings.plan_cache_ttl_seconds)
        took_ms = _elapsed_ms(started_at)
        _log_request(
            plan,
            candidates=len(candidates),
            cache_hit=False,
            routing_calls=route_res.external_calls,
            took_ms=took_ms,
        )
        return PlanResult(
            plan=plan,
            cache_hit=False,
            routing_calls=route_res.external_calls,
            geocoding_calls=geo_calls,
            took_ms=took_ms,
        )

    def _cache_key(self, start: Coordinate, finish: Coordinate, request: PlanRequest) -> str:
        raw = (
            f"{start.lat:.5f},{start.lng:.5f}|{finish.lat:.5f},{finish.lng:.5f}|"
            f"{self._settings.routing_profile}|{request.route_preference.value}|"
            f"{request.strategy}|{request.options.stop_penalty:.2f}|"
            f"{request.vehicle.mpg:.2f}|{request.vehicle.range_miles:.2f}|"
            f"{request.start_gallons:.3f}|{self._index.checksum}"
        )
        return "plan:" + hashlib.sha256(raw.encode("ascii")).hexdigest()[:24]


def _elapsed_ms(started_at: float) -> int:
    return int((time.perf_counter() - started_at) * 1000.0)


def _log_request(
    plan: RoutePlan,
    *,
    candidates: int,
    cache_hit: bool,
    routing_calls: int,
    took_ms: int,
) -> None:
    logger.info(
        "route_plan miles=%.1f candidates=%d strategy=%s stops=%d "
        "cache=%s routing_calls=%d took_ms=%d",
        plan.route.distance_miles,
        candidates,
        plan.strategy,
        len(plan.fuel_plan.stops),
        "hit" if cache_hit else "miss",
        routing_calls,
        took_ms,
    )
