from collections.abc import Sequence
from typing import ClassVar

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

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
    validate_reachability,
)


def solve_exact_milp(
    nodes: Sequence[RouteNode],
    problem: FuelProblem,
    *,
    stop_penalty: float = 0.0,
    max_stops: int | None = None,
    allowed_stop_indices: set[int] | None = None,
    disjoint_stop_windows: Sequence[Sequence[int]] = (),
) -> FuelPlan:
    validate_reachability(nodes, problem)

    m = len(nodes) - 1  # number of non-destination nodes (0..m-1)
    mpg = problem.vehicle.mpg
    tank = problem.vehicle.tank_gallons
    distance = problem.distance_miles
    use_binary = stop_penalty > 0.0 or max_stops is not None

    # Variables: [buy_0..buy_{m-1}, arrival_0..arrival_m, (optional stop_0..stop_{m-1})]
    num_buy = m
    num_arr = m + 1
    num_stop = m if use_binary else 0
    total_vars = num_buy + num_arr + num_stop

    c = np.zeros(total_vars, dtype=np.float64)
    lb = np.zeros(total_vars, dtype=np.float64)
    ub = np.zeros(total_vars, dtype=np.float64)
    integrality = np.zeros(total_vars, dtype=np.int8)

    caps = [0.0] * m
    for i in range(m):
        can_use = nodes[i].sells_fuel and (
            allowed_stop_indices is None or i in allowed_stop_indices
        )
        if can_use:
            cap = min(tank, max(0.0, (distance - nodes[i].mile) / mpg))
            caps[i] = cap
            c[i] = nodes[i].price
            ub[i] = cap

    # Arrival fuel bounds: arrival_0 == start_gallons, arrival_i in [0, tank]
    lb[num_buy] = problem.start_gallons
    ub[num_buy] = problem.start_gallons
    for i in range(1, num_arr):
        lb[num_buy + i] = 0.0
        ub[num_buy + i] = tank

    if use_binary:
        stop_offset = num_buy + num_arr
        for i in range(m):
            if caps[i] > 0.0:
                c[stop_offset + i] = stop_penalty
                ub[stop_offset + i] = 1.0
                integrality[stop_offset + i] = 1
        # Starting empty requires buying at origin (node 0).
        if problem.start_gallons <= EPS and caps[0] > 0.0:
            lb[stop_offset] = 1.0

    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    con_lb: list[float] = []
    con_ub: list[float] = []
    row_idx = 0

    # 1. Flow conservation: arrival_{i+1} - arrival_i - buy_i == -seg_gallons_i
    for i in range(m):
        seg_gal = (nodes[i + 1].mile - nodes[i].mile) / mpg
        rows.extend((row_idx, row_idx, row_idx))
        cols.extend((num_buy + i + 1, num_buy + i, i))
        vals.extend((1.0, -1.0, -1.0))
        con_lb.append(-seg_gal)
        con_ub.append(-seg_gal)
        row_idx += 1

    # 2. Tank capacity: arrival_i + buy_i <= tank
    for i in range(m):
        rows.extend((row_idx, row_idx))
        cols.extend((num_buy + i, i))
        vals.extend((1.0, 1.0))
        con_lb.append(-np.inf)
        con_ub.append(tank)
        row_idx += 1

    # 3. Stop indicator linking: buy_i - cap_i * stop_i <= 0
    if use_binary:
        stop_offset = num_buy + num_arr
        for i in range(m):
            if caps[i] > 0.0:
                rows.extend((row_idx, row_idx))
                cols.extend((i, stop_offset + i))
                vals.extend((1.0, -caps[i]))
                con_lb.append(-np.inf)
                con_ub.append(0.0)
                row_idx += 1

        if max_stops is not None:
            for i in range(m):
                if caps[i] > 0.0:
                    rows.append(row_idx)
                    cols.append(stop_offset + i)
                    vals.append(1.0)
            con_lb.append(-np.inf)
            con_ub.append(float(max_stops))
            row_idx += 1

        for window in disjoint_stop_windows:
            active = [i for i in window if caps[i] > 0.0]
            if active:
                for i in active:
                    rows.append(row_idx)
                    cols.append(stop_offset + i)
                    vals.append(1.0)
                con_lb.append(1.0)
                con_ub.append(1.0)
                row_idx += 1

    matrix = csc_matrix((vals, (rows, cols)), shape=(row_idx, total_vars), dtype=np.float64)
    result = milp(
        c=c,
        integrality=integrality,
        bounds=Bounds(lb, ub),
        constraints=LinearConstraint(matrix, con_lb, con_ub),
    )

    if not result.success or result.x is None:
        raise NoFeasiblePlanError(0.0, problem.distance_miles, reason="range_gap")

    purchases: list[tuple[StationOnRoute, float]] = []
    for i in range(m):
        bought = float(result.x[i])
        station = nodes[i].station
        if bought > EPS and station is not None:
            purchases.append((station, bought))

    return assemble_fuel_plan(purchases, problem)


class ExactCheapest:
    name: ClassVar[str] = "cheapest-exact"

    def __init__(self, options: StrategyOptions) -> None:
        self._options = options

    def plan(self, problem: FuelProblem) -> FuelPlan:
        if problem.distance_miles <= EPS:
            return empty_fuel_plan(problem)
        nodes = build_route_nodes(problem)
        return solve_exact_milp(nodes, problem, stop_penalty=float(self._options.stop_penalty))
