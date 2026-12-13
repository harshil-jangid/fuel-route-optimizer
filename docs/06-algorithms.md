# 06 · Fuel strategies and their algorithms

How each strategy picks stops and gallons, why the default is optimal, and the edge cases that remain.

## The problem every strategy solves

Input is a `FuelProblem` ([05-lld.md](05-lld.md)): candidate stations sorted by mile marker, each with a price; the route distance; the vehicle (range 500 miles, 10 mpg, tank 50 gallons); starting fuel; and the start-fill window.

The route becomes a list of nodes:

- **Origin** at mile 0. It sells fuel at the price of the cheapest candidate within `START_FILL_WINDOW_MILES` (50) of the start, and a purchase there is reported as a stop at that station. This models leaving empty and filling up on the way out of town. With no candidate in the window, the origin sells nothing.
- **Each candidate station**, by mile.
- **Destination**, priced at $0, so no strategy buys fuel it would carry past the end.

Every strategy must satisfy the same contract:

1. The tank never goes below zero between nodes.
2. No leg between fills exceeds the vehicle's range.
3. No purchase exceeds the tank's free space.
4. `gallons_bought + start_gallons >= gallons_used` and the truck reaches the destination.
5. Stop costs are rounded half-up to cents; the total is their sum.
6. An impossible trip raises `NoFeasiblePlan` with the gap's start and end miles.

## `cheapest` (default): greedy cheapest-ahead

```text
fuel = start_gallons
node = origin
while node is not destination:
    reach = node.mile + (range if node sells fuel else fuel * mpg)
    window = nodes after node with mile <= reach
    if window is empty: raise NoFeasiblePlan(node.mile, next_node.mile)
    cheaper = first node in window with price < node.price
    if cheaper:
        buy = max(0, (cheaper.mile - node.mile) / mpg - fuel)
        target = cheaper
    else:
        buy = tank - fuel
        target = cheapest node in window, farthest on ties
    record a stop if buy > 0
    fuel += buy - (target.mile - node.mile) / mpg
    node = target
```

**Why it is optimal.** At any station, fuel bought here is only worth carrying until the next cheaper station is reached, since anything beyond that could be bought cheaper later. If a cheaper station is within range, buying exactly enough to reach it is best. If none is, this is the cheapest fuel within reach, so filling up is best, and the next stop should be the cheapest reachable station. The destination priced at $0 is always "cheaper", which is why the truck arrives near empty.

**Your two cases:**

| Case | What greedy does |
| --- | --- |
| Cheap station far ahead, within range | Buys just enough to reach it, then buys there. At $3.50 now, $2.80 at mile 450, destination at mile 900: 45 gallons at $3.50, then 45 at $2.80 |
| Cheap station beyond range | Fills up at the cheapest station it can reach, and continues from there |
| Cheap station close by | Buys just enough to get there, then fills up there if nothing cheaper is ahead |

**Cost**: O(n · k) for n candidates and k stations per 500-mile window. After the cheapest-per-city cut that is well inside the 100 ms budget.

**Evidence**: on 3,000 random small trips with deliberate price ties, greedy matched an exact solver on every feasible trip (0 mismatches; both agreed on all 1,839 infeasible ones). The script was a prototype for the Phase 4 property test.

## `cheapest-exact`: dynamic program

The same objective solved exactly, plus an optional `stop_penalty` in dollars per stop.

- State: (node, fuel in tank on arrival), with fuel in steps of 0.1 gallon (501 levels).
- Transition: at a node, choose fuel on departure from arrival up to the tank (buying the difference at the node's price, plus `stop_penalty` if anything is bought); move to any later node within reach.
- Answer: the cheapest state at the destination, traced back to stops and gallons.

**Why it exists**

1. It is the reference that proves greedy correct in tests.
2. With `stop_penalty > 0` it fixes the "many tiny savings" case below, which greedy cannot express.

**Cost**: grows with nodes × fuel levels × reachable nodes. Measured in Phase 4 against a coast-to-coast route; target under 300 ms, with NumPy if needed. Greedy stays the default either way.

## `fewest-stops`: farthest reach, cheapest on ties

1. Find the minimum number of stops: at each node, fill up and go to the farthest reachable node (classic interval covering).
2. Among plans with that many stops, buy as cheaply as possible: run the exact solver restricted to that stop count.

It shows that strategies swap without service changes, and it is what a driver who hates stopping would pick.

## `least-detour` (not built)

An example of adding a strategy: minimize the total `off_route_miles` of chosen stops, cheapest on ties. One class and one registry line.

## Edge cases

| Case | Behavior | Handling |
| --- | --- | --- |
| Many tiny savings | Prices falling 1 cent every 50 miles: greedy makes 20 stops on a 1,000-mile trip to save about $9.50 at 10 mpg, where flat prices need 2 | Cost-optimal by definition. Measure stop counts on real routes; offer `cheapest-exact` with `stop_penalty` or `fewest-stops` |
| Leftover fuel has value in real life | A truck starting another trip might want a full tank of cheap fuel | Out of scope; the brief prices this trip. Noted in the README |
| Detours ignored | A station 5 miles off costs about one extra gallon not counted | `off_route_miles` per stop; detour costing listed as a next step |
| No station near an empty start | Cannot leave | 422 `no-feasible-plan` at mile 0; `start_fuel_gallons` lets the caller start with fuel |
| Gap of exactly 500 miles | Boundary | Reachable (`<=`); covered by a test |
| Equal prices | Ambiguous | Greedy prefers the farther station; fewer stops at equal cost |
| Station at mile 0 or at the destination | Boundary | Mile 0 is part of the start window; a station at the destination is never bought from |
| Floating-point drift | Tiny negative fuel | Comparisons use a 1e-9 tolerance; gallons are rounded to 3 decimals at output |
| Route passes a city twice | One mile marker per station | Nearest route point wins; rare on interstate routes |
