from collections.abc import Sequence
from typing import ClassVar

from apps.core.exceptions import NoFeasiblePlanError
from apps.planner.domain import FuelPlan, StationOnRoute
from apps.planner.strategies.base import (
    EPS,
    FuelProblem,
    RouteNode,
    StrategyOptions,
    assemble_fuel_plan,
    build_route_nodes,
    empty_fuel_plan,
)


def _compute_next_cheaper(nodes: Sequence[RouteNode]) -> list[int | None]:
    n = len(nodes)
    next_cheaper: list[int | None] = [None] * n
    stack: list[int] = []
    for idx in range(n - 1, -1, -1):
        price = nodes[idx].price
        while stack and nodes[stack[-1]].price >= price:
            stack.pop()
        next_cheaper[idx] = stack[-1] if stack else None
        stack.append(idx)
    return next_cheaper


class GreedyCheapest:
    name: ClassVar[str] = "cheapest"

    def __init__(self, options: StrategyOptions) -> None:
        self._options = options

    def plan(self, problem: FuelProblem) -> FuelPlan:
        if problem.distance_miles <= EPS:
            return empty_fuel_plan(problem)

        nodes = build_route_nodes(problem)
        next_cheaper = _compute_next_cheaper(nodes)
        mpg = problem.vehicle.mpg
        tank = problem.vehicle.tank_gallons
        max_range = problem.vehicle.range_miles

        fuel = problem.start_gallons
        idx = 0
        last_idx = len(nodes) - 1
        purchases: list[tuple[StationOnRoute, float]] = []

        while idx < last_idx:
            current = nodes[idx]
            reach = current.mile + (max_range if current.sells_fuel else fuel * mpg)
            if nodes[idx + 1].mile > reach + EPS:
                raise NoFeasiblePlanError(current.mile, nodes[idx + 1].mile, reason="range_gap")

            nc = next_cheaper[idx]
            if nc is not None and nodes[nc].mile <= reach + EPS:
                needed = (nodes[nc].mile - current.mile) / mpg
                buy = max(0.0, needed - fuel) if current.sells_fuel else 0.0
                target = nc
            else:
                buy = max(0.0, tank - fuel)
                target = _cheapest_reachable(nodes, idx, reach)

            if buy > EPS and current.station is not None:
                purchases.append((current.station, buy))

            fuel += buy - (nodes[target].mile - current.mile) / mpg
            idx = target

        return assemble_fuel_plan(purchases, problem)


def _cheapest_reachable(nodes: Sequence[RouteNode], start_idx: int, reach: float) -> int:
    best_idx = start_idx + 1
    best_price = nodes[best_idx].price
    for j in range(start_idx + 2, len(nodes)):
        if nodes[j].mile > reach + EPS:
            break
        # On equal prices, prefer the farther station to minimize stops.
        if nodes[j].price <= best_price + EPS:
            best_price = nodes[j].price
            best_idx = j
    return best_idx
