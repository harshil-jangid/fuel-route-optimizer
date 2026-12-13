import random
import time
from decimal import Decimal

import pytest

from apps.core.exceptions import NoFeasiblePlanError, UnknownStrategyError
from apps.core.geo import Coordinate
from apps.core.money import compute_stop_cost, quantize_gallons, quantize_price
from apps.planner.domain import FuelPlan, Station, StationOnRoute, Vehicle
from apps.planner.strategies.base import FuelProblem, StrategyOptions
from apps.planner.strategies.registry import STRATEGIES, build_strategy


def _stop(sid: int, mile: float, price: str) -> StationOnRoute:
    return StationOnRoute(
        station=Station(
            id=sid,
            name=f"STOP #{sid}",
            address="I-80",
            city="City",
            state="IL",
            point=Coordinate(40.0, -90.0),
            price=Decimal(price),
        ),
        mile=mile,
        off_route_miles=0.5,
    )


def _assert_valid_plan(problem: FuelProblem, plan: FuelPlan) -> None:
    vehicle = problem.vehicle
    tank = vehicle.tank_gallons
    mpg = vehicle.mpg
    fuel = problem.start_gallons
    last_mile = 0.0

    # Verify invoice reconciliation on every stop
    for stop in plan.stops:
        expected_cost = compute_stop_cost(stop.gallons, quantize_price(stop.stop.station.price))
        assert stop.cost == expected_cost
    assert plan.total_cost == sum((s.cost for s in plan.stops), Decimal("0.00"))
    assert plan.gallons_bought == sum((s.gallons for s in plan.stops), Decimal("0.000"))

    if problem.distance_miles == 0:
        assert plan.stops == ()
        assert plan.total_cost == Decimal("0.00")
        return

    # Simulate physical tank along the route
    for idx, stop in enumerate(plan.stops):
        # First stop when starting empty is anchored at mile 0 for fuel accounting.
        effective_mile = 0.0 if (idx == 0 and problem.start_gallons == 0.0) else stop.stop.mile
        leg = effective_mile - last_mile
        assert leg >= -1e-6
        assert leg <= vehicle.range_miles + 1e-6
        fuel -= leg / mpg
        assert fuel >= -1e-2
        fuel += float(stop.gallons)
        assert fuel <= tank + 1e-2
        last_mile = effective_mile

    final_leg = problem.distance_miles - last_mile
    assert final_leg <= vehicle.range_miles + 1e-6
    fuel -= final_leg / mpg
    assert fuel >= -1e-2

    expected_used = quantize_gallons(problem.distance_miles / mpg)
    assert plan.gallons_used == expected_used
    assert float(plan.gallons_bought) + problem.start_gallons >= float(plan.gallons_used) - 0.02


@pytest.mark.parametrize("strategy_name", sorted(STRATEGIES))
def test_strategy_contract_on_standard_trip(strategy_name: str) -> None:
    stations = (
        _stop(1, 10.0, "3.500"),
        _stop(2, 200.0, "3.200"),
        _stop(3, 450.0, "2.800"),
        _stop(4, 700.0, "3.100"),
    )
    problem = FuelProblem(
        stations=stations,
        distance_miles=900.0,
        vehicle=Vehicle(mpg=10.0, range_miles=500.0),
        start_gallons=0.0,
        start_fill_window_miles=50.0,
    )
    plan = build_strategy(strategy_name).plan(problem)
    _assert_valid_plan(problem, plan)
    assert len(plan.stops) >= 2


@pytest.mark.parametrize("strategy_name", sorted(STRATEGIES))
def test_strategy_contract_zero_mile_and_infeasible_cases(strategy_name: str) -> None:
    strategy = build_strategy(strategy_name)
    vehicle = Vehicle(mpg=10.0, range_miles=500.0)

    # Zero-mile trip
    zero_plan = strategy.plan(FuelProblem((), 0.0, vehicle, 0.0, 50.0))
    _assert_valid_plan(FuelProblem((), 0.0, vehicle, 0.0, 50.0), zero_plan)

    # Empty start with no station within 50 miles
    with pytest.raises(NoFeasiblePlanError) as exc_start:
        strategy.plan(FuelProblem((_stop(1, 80.0, "3.000"),), 300.0, vehicle, 0.0, 50.0))
    assert exc_start.value.reason == "no_station_near_start"
    assert exc_start.value.gap_start_mile == 0.0
    assert exc_start.value.gap_end_mile == 80.0

    # Gap > 500 miles mid-route
    gap_problem = FuelProblem(
        (_stop(1, 10.0, "3.000"), _stop(2, 550.0, "3.000")),
        distance_miles=700.0,
        vehicle=vehicle,
        start_gallons=0.0,
        start_fill_window_miles=50.0,
    )
    with pytest.raises(NoFeasiblePlanError) as exc_gap:
        strategy.plan(gap_problem)
    assert exc_gap.value.reason == "range_gap"
    assert exc_gap.value.gap_start_mile == 0.0
    assert exc_gap.value.gap_end_mile == 550.0


def test_greedy_cheaper_ahead_fill_up_and_boundaries() -> None:
    vehicle = Vehicle(mpg=10.0, range_miles=500.0)
    greedy = build_strategy("cheapest")

    # Cheaper station at mile 450 ($2.80 vs $3.50): buy 45 gal at start, 45 gal at 450
    p1 = FuelProblem(
        (_stop(1, 5.0, "3.500"), _stop(2, 450.0, "2.800")),
        distance_miles=900.0,
        vehicle=vehicle,
        start_gallons=0.0,
        start_fill_window_miles=50.0,
    )
    plan1 = greedy.plan(p1)
    assert len(plan1.stops) == 2
    assert plan1.stops[0].gallons == Decimal("45.000")
    assert plan1.stops[1].gallons == Decimal("45.000")
    assert plan1.total_cost == Decimal("283.50")

    # Full-tank start on 300-mile trip -> 0 stops, $0.00
    p2 = FuelProblem(
        (_stop(1, 100.0, "3.000"),),
        distance_miles=300.0,
        vehicle=vehicle,
        start_gallons=50.0,
        start_fill_window_miles=50.0,
    )
    plan2 = greedy.plan(p2)
    assert plan2.stops == ()
    assert plan2.total_cost == Decimal("0.00")

    # Partial start fuel (20 gal = 200 mi) ignores start fill window
    p3 = FuelProblem(
        (_stop(1, 150.0, "3.000"),),
        distance_miles=400.0,
        vehicle=vehicle,
        start_gallons=20.0,
        start_fill_window_miles=50.0,
    )
    plan3 = greedy.plan(p3)
    assert len(plan3.stops) == 1
    assert plan3.stops[0].stop.station.id == 1
    assert plan3.stops[0].gallons == Decimal("20.000")

    # Exact 500-mile boundary gap is reachable
    p4 = FuelProblem(
        (_stop(1, 10.0, "3.000"), _stop(2, 500.0, "3.200")),
        distance_miles=1000.0,
        vehicle=vehicle,
        start_gallons=0.0,
        start_fill_window_miles=50.0,
    )
    plan4 = greedy.plan(p4)
    assert len(plan4.stops) == 2
    assert plan4.stops[0].gallons == Decimal("50.000")
    assert plan4.stops[1].gallons == Decimal("50.000")


def test_greedy_matches_exact_milp_on_200_seeded_random_routes() -> None:
    rng = random.Random(20261213)
    vehicle = Vehicle(mpg=10.0, range_miles=500.0)
    greedy = build_strategy("cheapest")
    exact = build_strategy("cheapest-exact")
    fewest = build_strategy("fewest-stops")

    feasible_count = 0
    infeasible_count = 0

    for case in range(200):
        distance = rng.uniform(120.0, 2200.0)
        n_stations = rng.randint(2, 35)
        miles = sorted(rng.uniform(0.5, distance - 0.5) for _ in range(n_stations))
        # Deduplicate close miles and include deliberate price ties
        price_pool = ["2.850", "3.000", "3.000", "3.150", "3.400", "3.750", "4.100"]
        stations: list[StationOnRoute] = []
        for idx, mile in enumerate(miles):
            if stations and mile - stations[-1].mile < 0.5:
                continue
            stations.append(_stop(idx + 1, mile, rng.choice(price_pool)))

        start_gallons = rng.choice([0.0, 0.0, 0.0, 15.0, 50.0])
        problem = FuelProblem(
            stations=tuple(stations),
            distance_miles=distance,
            vehicle=vehicle,
            start_gallons=start_gallons,
            start_fill_window_miles=50.0,
        )

        try:
            g_plan = greedy.plan(problem)
        except NoFeasiblePlanError:
            infeasible_count += 1
            with pytest.raises(NoFeasiblePlanError):
                exact.plan(problem)
            with pytest.raises(NoFeasiblePlanError):
                fewest.plan(problem)
            continue

        feasible_count += 1
        e_plan = exact.plan(problem)
        f_plan = fewest.plan(problem)

        _assert_valid_plan(problem, g_plan)
        _assert_valid_plan(problem, e_plan)
        _assert_valid_plan(problem, f_plan)

        # Greedy and continuous MILP must agree on optimal cost (allowing penny rounding per stop)
        max_rounding_diff = Decimal("0.01") * max(2, len(g_plan.stops) + len(e_plan.stops))
        assert abs(g_plan.total_cost - e_plan.total_cost) <= max_rounding_diff, (
            f"case {case}: greedy={g_plan.total_cost} exact={e_plan.total_cost}"
        )
        # Fewest stops never exceeds greedy stop count, and never beats optimal cost
        assert len(f_plan.stops) <= len(g_plan.stops)
        assert f_plan.total_cost + max_rounding_diff >= e_plan.total_cost

    assert feasible_count > 50
    assert infeasible_count > 10


def test_stop_penalty_reduces_micro_stops() -> None:
    # Prices falling 1 cent every 50 miles -> greedy stops at every station
    stations = tuple(_stop(i + 1, float(i * 50 + 5), f"{3.50 - i * 0.01:.3f}") for i in range(20))
    problem = FuelProblem(
        stations=stations,
        distance_miles=1000.0,
        vehicle=Vehicle(mpg=10.0, range_miles=500.0),
        start_gallons=0.0,
        start_fill_window_miles=50.0,
    )
    greedy_plan = build_strategy("cheapest").plan(problem)
    penalized_plan = build_strategy(
        "cheapest-exact", StrategyOptions(stop_penalty=Decimal("10.00"))
    ).plan(problem)

    assert len(greedy_plan.stops) >= 15
    assert len(penalized_plan.stops) <= 4
    _assert_valid_plan(problem, penalized_plan)


def test_registry_unknown_strategy_lists_valid_names() -> None:
    with pytest.raises(UnknownStrategyError) as exc:
        build_strategy("teleport")
    assert exc.value.strategy == "teleport"
    assert exc.value.valid_strategies == ("cheapest", "cheapest-exact", "fewest-stops")


def test_coast_to_coast_300_stations_timing() -> None:
    rng = random.Random(42)
    stations = tuple(
        _stop(i + 1, float(i * 9.2 + 2.0), f"{rng.uniform(2.8, 4.2):.3f}") for i in range(300)
    )
    problem = FuelProblem(
        stations=stations,
        distance_miles=2800.0,
        vehicle=Vehicle(mpg=10.0, range_miles=500.0),
        start_gallons=0.0,
        start_fill_window_miles=50.0,
    )

    t0 = time.perf_counter()
    g_plan = build_strategy("cheapest").plan(problem)
    greedy_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    e_plan = build_strategy("cheapest-exact").plan(problem)
    exact_ms = (time.perf_counter() - t1) * 1000.0

    t2 = time.perf_counter()
    f_plan = build_strategy("fewest-stops").plan(problem)
    fewest_ms = (time.perf_counter() - t2) * 1000.0

    assert abs(g_plan.total_cost - e_plan.total_cost) <= Decimal("0.10")
    assert len(f_plan.stops) <= len(g_plan.stops)
    assert greedy_ms < 5.0, f"greedy took {greedy_ms:.2f} ms"
    assert exact_ms < 100.0, f"exact MILP took {exact_ms:.2f} ms"
    assert fewest_ms < 100.0, f"fewest-stops MILP took {fewest_ms:.2f} ms"
