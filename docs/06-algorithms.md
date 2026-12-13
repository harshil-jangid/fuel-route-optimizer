# 06 · Fuel strategies and their algorithms

How each strategy picks stops and gallons, why the default is optimal, and the edge cases that remain.

## The problem every strategy solves

Input is a `FuelProblem` ([05-lld.md](05-lld.md)): candidate stations sorted strictly by `(mile, price)` with no duplicate mile markers; the route distance; the vehicle (range 500 miles, 10 mpg, tank 50 gallons); starting fuel; and the start-fill window.

### Node graph construction (shared by every strategy)

If `distance_miles == 0`, every strategy immediately returns an empty `FuelPlan` (`stops=()`, `gallons_bought=0`, `gallons_used=0`, `total_cost=0`).

Otherwise, the route becomes a strictly ordered list of nodes `[origin, s_1, ..., s_m, destination]`:

- **When `start_gallons == 0` (default empty start):**
  - Pick the cheapest candidate station `s_0` within `[0, start_fill_window_miles]` (farthest on price ties).
  - If none exists, raise `NoFeasiblePlan(0.0, first_station_or_dest, reason="no_station_near_start")`.
  - **Origin** sits at mile `0` selling fuel at `s_0.price` (a purchase there is reported as a stop at `s_0`, carrying `s_0`'s real `mile_marker`).
  - **No duplicate nodes:** `s_0` itself and any strictly dominated stations before `s_0.mile` (which are both closer and no cheaper than `s_0`) are excluded from `[s_1, ..., s_m]`. Remaining stations stay at their true mile markers (`> 0`).
  - This guarantees `gallons_bought == gallons_used`, `s_0` is never visited twice, and every node has strictly increasing miles.
- **When `start_gallons > 0` (caller starts with fuel):**
  - The start-fill window is inactive. **Origin** sits at mile `0` with `price = +inf` (sells nothing; initial reach is `start_gallons * mpg`).
  - All candidate stations with `0 < mile < distance_miles` remain in `[s_1, ..., s_m]` at their true mile markers.
- **Destination** sits at `distance_miles`, priced at `$0`, so no strategy buys fuel it would carry past the end.

### Shared contract

Every strategy must satisfy the same contract:

1. The tank never goes below zero between nodes.
2. No leg between fills exceeds the vehicle's range.
3. No purchase exceeds the tank's free space.
4. `gallons_bought + start_gallons >= gallons_used` and the truck reaches the destination.
5. Each station's price is rounded to 3 decimals, `gallons` is rounded to 3 decimals (`Decimal(f"{val:.6f}")` then quantized), `cost = round_cents(gallons * price)` half-up, and `total_cost` is the exact sum of stop costs so every line reconciles to the penny.
6. An impossible trip raises `NoFeasiblePlan` with `gap_start_mile`, `gap_end_mile`, and `reason` (`range_gap` or `no_station_near_start`).

## `cheapest` (default): greedy cheapest-ahead

Precompute `next_cheaper[i]` for every node in `O(n)` using a monotonic stack (the first index `j > i` with `nodes[j].price < nodes[i].price`).

```text
fuel = start_gallons
i = 0  # origin (price = s_0.price if start_gallons == 0 else +inf)
while i < last_index:
    sells = math.isfinite(nodes[i].price)
    reach = nodes[i].mile + (range if sells else fuel * mpg)
    if nodes[i + 1].mile > reach + EPS:
        raise NoFeasiblePlan(nodes[i].mile, nodes[i + 1].mile, reason="range_gap")

    nc = next_cheaper[i]
    if nc is not None and nodes[nc].mile <= reach + EPS:
        needed = (nodes[nc].mile - nodes[i].mile) / mpg
        buy = max(0.0, needed - fuel) if sells else 0.0
        target = nc
    else:
        # sells is guaranteed True here: when price == +inf, every finite station
        # (and destination at $0) is strictly cheaper, so the first branch always runs.
        buy = tank - fuel
        target = cheapest node j > i with nodes[j].mile <= reach + EPS (farthest on ties)

    record a stop if buy > EPS
    fuel += buy - (nodes[target].mile - nodes[i].mile) / mpg
    i = target
```

**Why it is optimal.** At any station, fuel bought here is only worth carrying until the next cheaper station is reached, since anything beyond that could be bought cheaper later. If a cheaper station is within range, buying exactly enough to reach it is optimal. If none is, this is the cheapest fuel within reach, so filling the tank is optimal, and the next stop should be the cheapest reachable station. The destination priced at `$0` is always cheaper, so the truck arrives near empty. When `start_gallons > 0`, `origin.price = +inf` ensures the algorithm buys nothing at origin and advances to the first reachable station (continuing without buying until fuel is needed or a cheaper fill is optimal).

**Worked examples:**

| Case | What greedy does |
| --- | --- |
| Cheap station far ahead, within range | Buys just enough to reach it, then buys there. At `$3.50` now, `$2.80` at mile 450, destination at mile 900: 45 gallons at `$3.50`, then 45 at `$2.80` |
| Cheap station beyond range | Fills up at the cheapest station it can reach, and continues from there |
| Cheap station close by | Buys just enough to get there, then fills up there if nothing cheaper is ahead |

**Complexity**: `O(n)` amortized for `next_cheaper` + window scan (strictly `O(n log n)` worst case; `< 5 ms` on a coast-to-coast route).

## `cheapest-exact`: exact continuous MILP (`scipy.optimize.milp`)

Solves the exact continuous problem (zero discretization error) with optional per-stop penalty `stop_penalty` in dollars:

- **Decision variables** for each refueling node `i` (where `sells` is true):
  - Continuous `buy_i ∈ [0, tank]` (gallons purchased at node `i`)
  - Continuous `arrival_i ∈ [0, tank]` (fuel in tank on arrival at node `i`)
  - Binary `stop_i ∈ {0, 1}` (present only when `stop_penalty > 0` or a stop-count constraint is active)
- **Constraints:**
  - `arrival_0 = start_gallons`
  - Flow conservation: `arrival_{i+1} = arrival_i + buy_i - (mile_{i+1} - mile_i) / mpg`
  - Tank capacity: `arrival_i + buy_i <= tank`
  - Non-negative arrival: `arrival_i >= 0`
  - Linking (when `stop_i` is active): `buy_i <= tank * stop_i`
- **Objective:** minimize `sum(price_i * buy_i + stop_penalty * stop_i)`.

**Why MILP instead of discretized DP:**
1. **Truly exact:** Continuous `buy_i` has zero `0.1`-gallon rounding error, so when `stop_penalty == 0` it matches `cheapest` (greedy) to floating-point precision on every feasible route, making it a rock-solid test oracle.
2. **Fast:** Uses `scipy.optimize.milp` (HiGHS, already bundled in SciPy) — solves 300+ station coast-to-coast routes in **under 50 ms** (versus seconds for an `O(n · F²)` discretized DP).
3. **Flexible:** Cleanly handles `stop_penalty > 0` (eliminating "many tiny savings" stops) and exact stop-count limits for `fewest-stops`.

## `fewest-stops`: minimum stops, then lowest cost

1. **Find minimum stop count `K_min`** in `O(n)` via greedy interval covering (at each node, fill full and jump to the farthest reachable node).
2. **Minimize cost subject to `sum(stop_i) <= K_min`** using the exact MILP solver above.

This guarantees the fewest possible stops **and** the mathematically cheapest continuous fuel plan among all `K_min`-stop plans.

## `least-detour` (not built)

An example of adding a strategy: minimize total `off_route_miles` of chosen stops, cheapest on ties. One class and one registry line.

## Edge cases

| Case | Behavior | Handling |
| --- | --- | --- |
| Identical start and finish (`distance_miles == 0`) | 0-mile trip | Returns empty `FuelPlan` (`$0.00`, 0 stops); service skips ORS call |
| Many tiny savings | Prices falling 1 cent every 50 miles: greedy makes ~20 stops on a 1,000-mile trip to save ~$9.50 | Cost-optimal by definition; `cheapest-exact` with `stop_penalty` or `fewest-stops` trades a few dollars for far fewer stops |
| Leftover fuel has value in real life | A truck starting another trip might want a full tank of cheap fuel | Out of scope; the brief prices this trip. Noted in the README |
| Detours ignored | A station 5 miles off costs about one extra gallon not counted | `off_route_miles` reported per stop; detour costing listed as a next step |
| No station near an empty start | Cannot leave on 0 gallons | 422 `no-feasible-plan` with `reason="no_station_near_start"`; `start_fuel_gallons` lets caller start with fuel |
| Gap of exactly 500 miles | Boundary | Reachable (`<=` within `1e-9` epsilon); covered by a test |
| Equal prices | Ambiguous | Greedy prefers the farther station; fewer stops at equal cost |
| Neighboring cities snapping to same mile | Duplicate mile marker | Deduplicated to cheapest per mile in `StationIndex` before planning |
| Floating-point drift | Tiny negative fuel | Comparisons use `EPS = 1e-9`; `float` converts to `Decimal` via `Decimal(f"{v:.6f}")` before quantizing |
| Route passes a city twice | One mile marker per station | Nearest route point wins; rare on interstate routes |
