from collections.abc import Sequence
from typing import ClassVar

from apps.core.exceptions import NoFeasiblePlanError
from apps.planner.domain import FuelPlan
from apps.planner.strategies.base import (
    EPS,
    FuelProblem,
    RouteNode,
    StrategyOptions,
    build_route_nodes,
    empty_fuel_plan,
)
from apps.planner.strategies.exact import solve_exact_milp


def _minimum_stops_needed(nodes: Sequence[RouteNode], problem: FuelProblem) -> int:
    max_range = problem.vehicle.range_miles
    distance = problem.distance_miles
    last_idx = len(nodes) - 1

    if problem.start_gallons > EPS:
        initial_reach = problem.start_gallons * problem.vehicle.mpg
        if distance <= initial_reach + EPS:
            return 0
        # Must make first stop at a selling station reachable on starting fuel.
        first_stop_idx = _farthest_reachable_index(nodes, 0, initial_reach)
        if first_stop_idx == 0:
            raise NoFeasiblePlanError(0.0, nodes[1].mile, reason="range_gap")
        idx = first_stop_idx
        stops = 1
    else:
        idx = 0
        stops = 1

    while nodes[idx].mile + max_range < distance - EPS:
        reach = nodes[idx].mile + max_range
        farthest = _farthest_reachable_index(nodes, idx, reach)
        if farthest == idx:
            next_mile = nodes[idx + 1].mile if idx + 1 <= last_idx else distance
            raise NoFeasiblePlanError(nodes[idx].mile, next_mile, reason="range_gap")
        idx = farthest
        stops += 1

    return stops


def _farthest_reachable_index(nodes: Sequence[RouteNode], start_idx: int, reach: float) -> int:
    farthest = start_idx
    last_station_idx = len(nodes) - 2
    for j in range(start_idx + 1, last_station_idx + 1):
        if nodes[j].mile <= reach + EPS:
            farthest = j
        else:
            break
    return farthest


def _k_min_stop_windows(
    nodes: Sequence[RouteNode],
    problem: FuelProblem,
    k_min: int,
) -> tuple[set[int], tuple[tuple[int, ...], ...]]:
    m = len(nodes) - 1
    max_range = problem.vehicle.range_miles
    distance = problem.distance_miles

    # Forward upper bound on mile of the t-th stop (0-indexed stop number).
    fwd_max: list[float] = []
    if problem.start_gallons > EPS:
        reach = problem.start_gallons * problem.vehicle.mpg
        idx = _farthest_reachable_index(nodes, 0, reach)
        fwd_max.append(nodes[idx].mile)
        for _ in range(1, k_min):
            idx = _farthest_reachable_index(nodes, idx, nodes[idx].mile + max_range)
            fwd_max.append(nodes[idx].mile)
    else:
        idx = 0
        fwd_max.append(0.0)
        for _ in range(1, k_min):
            idx = _farthest_reachable_index(nodes, idx, nodes[idx].mile + max_range)
            fwd_max.append(nodes[idx].mile)

    # Backward lower bound on mile of the t-th stop to still reach destination in remaining stops.
    bwd_min = [0.0] * k_min
    target_mile = distance
    for t in range(k_min - 1, -1, -1):
        earliest = target_mile - max_range
        # Find earliest selling node at or after `earliest`.
        chosen_mile = earliest
        for j in range(m):
            if nodes[j].sells_fuel and nodes[j].mile >= earliest - EPS:
                chosen_mile = nodes[j].mile
                break
        bwd_min[t] = chosen_mile
        target_mile = chosen_mile

    windows: list[tuple[int, ...]] = []
    allowed: set[int] = set()
    for t in range(k_min):
        lo = bwd_min[t] - EPS
        hi = fwd_max[t] + EPS
        win = tuple(i for i in range(m) if nodes[i].sells_fuel and lo <= nodes[i].mile <= hi)
        windows.append(win)
        allowed.update(win)

    # Only enforce exact == 1 window constraints when all windows are pairwise disjoint.
    disjoint = all(bwd_min[t + 1] > fwd_max[t] + EPS for t in range(k_min - 1))
    return allowed, tuple(windows) if disjoint else ()


class FewestStops:
    name: ClassVar[str] = "fewest-stops"

    def __init__(self, options: StrategyOptions) -> None:
        self._options = options

    def plan(self, problem: FuelProblem) -> FuelPlan:
        if problem.distance_miles <= EPS:
            return empty_fuel_plan(problem)
        nodes = build_route_nodes(problem)
        k_min = _minimum_stops_needed(nodes, problem)
        if k_min == 0:
            return empty_fuel_plan(problem)
        allowed, disjoint_windows = _k_min_stop_windows(nodes, problem, k_min)
        return solve_exact_milp(
            nodes,
            problem,
            max_stops=k_min,
            allowed_stop_indices=allowed,
            disjoint_stop_windows=disjoint_windows,
        )
