import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar, Protocol

from apps.core.exceptions import NoFeasiblePlanError
from apps.core.money import compute_stop_cost, quantize_gallons, quantize_price
from apps.planner.domain import FuelPlan, FuelStop, StationOnRoute, Vehicle

EPS = 1e-9


@dataclass(frozen=True, slots=True)
class FuelProblem:
    stations: tuple[StationOnRoute, ...]
    distance_miles: float
    vehicle: Vehicle
    start_gallons: float
    start_fill_window_miles: float


@dataclass(frozen=True, slots=True)
class StrategyOptions:
    stop_penalty: Decimal = Decimal(0)


class FuelStrategy(Protocol):
    name: ClassVar[str]

    def plan(self, problem: FuelProblem) -> FuelPlan: ...


@dataclass(frozen=True, slots=True)
class RouteNode:
    mile: float
    price: float
    station: StationOnRoute | None

    @property
    def sells_fuel(self) -> bool:
        return self.station is not None and math.isfinite(self.price)


def empty_fuel_plan(problem: FuelProblem) -> FuelPlan:
    used = quantize_gallons(max(0.0, problem.distance_miles) / problem.vehicle.mpg)
    return FuelPlan(
        stops=(),
        gallons_bought=Decimal("0.000"),
        gallons_used=used,
        total_cost=Decimal("0.00"),
    )


def build_route_nodes(problem: FuelProblem) -> tuple[RouteNode, ...]:
    candidates = sorted(
        (s for s in problem.stations if 0.0 <= s.mile < problem.distance_miles - EPS),
        key=lambda s: (s.mile, quantize_price(s.station.price), s.station.id),
    )

    if problem.start_gallons <= EPS:
        eligible = [s for s in candidates if s.mile <= problem.start_fill_window_miles + EPS]
        if not eligible:
            next_mile = candidates[0].mile if candidates else problem.distance_miles
            raise NoFeasiblePlanError(0.0, next_mile, reason="no_station_near_start")
        start_station = min(
            eligible,
            key=lambda s: (quantize_price(s.station.price), -s.mile, s.station.id),
        )
        start_price = float(quantize_price(start_station.station.price))
        origin = RouteNode(mile=0.0, price=start_price, station=start_station)
        remaining = [
            RouteNode(
                mile=s.mile,
                price=float(quantize_price(s.station.price)),
                station=s,
            )
            for s in candidates
            if s.mile > start_station.mile + EPS
        ]
    else:
        origin = RouteNode(mile=0.0, price=math.inf, station=None)
        remaining = [
            RouteNode(
                mile=s.mile,
                price=float(quantize_price(s.station.price)),
                station=s,
            )
            for s in candidates
        ]

    destination = RouteNode(mile=problem.distance_miles, price=0.0, station=None)
    return (origin, *remaining, destination)


def validate_reachability(nodes: Sequence[RouteNode], problem: FuelProblem) -> None:
    max_range = problem.vehicle.range_miles
    for idx in range(len(nodes) - 1):
        reach = max_range if nodes[idx].sells_fuel else problem.start_gallons * problem.vehicle.mpg
        gap = nodes[idx + 1].mile - nodes[idx].mile
        if gap > reach + EPS:
            raise NoFeasiblePlanError(nodes[idx].mile, nodes[idx + 1].mile, reason="range_gap")


def assemble_fuel_plan(
    purchases: Sequence[tuple[StationOnRoute, float]],
    problem: FuelProblem,
) -> FuelPlan:
    stops: list[FuelStop] = []
    for station_on_route, raw_gallons in purchases:
        if raw_gallons <= 1e-6:
            continue
        gallons = quantize_gallons(raw_gallons)
        if gallons <= Decimal(0):
            continue
        price = quantize_price(station_on_route.station.price)
        cost = compute_stop_cost(gallons, price)
        stops.append(FuelStop(stop=station_on_route, gallons=gallons, cost=cost))

    gallons_bought = sum((stop.gallons for stop in stops), Decimal("0.000"))
    gallons_used = quantize_gallons(problem.distance_miles / problem.vehicle.mpg)
    total_cost = sum((stop.cost for stop in stops), Decimal("0.00"))
    return FuelPlan(
        stops=tuple(stops),
        gallons_bought=gallons_bought,
        gallons_used=gallons_used,
        total_cost=total_cost,
    )
