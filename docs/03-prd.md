# 03 · Product requirements

A dispatcher sends two US locations and gets back the route, where to fuel, how many gallons to buy at each stop and what the trip's fuel costs, fast enough to call interactively.

## Problem

Fuel is the largest variable cost of a truck trip, and diesel prices along one interstate vary by more than $1 a gallon. A planner that knows the route and every truck stop's price can choose stops that cut the bill, without a paid mapping call per decision.

## Users

- **Dispatcher or developer**: calls the API from Postman or another service with a start and a finish, reads the stops and the cost, opens the map link.
- **Reviewer at Spotter**: runs the project from the README in under 5 minutes and judges correctness, speed and code quality.

## In scope

- One endpoint that takes a start and a finish inside the US and returns the route geometry, fuel stops, gallons and cost per stop, and the trip total.
- A browser map of the route and its stops, built from the same plan without another routing call.
- Import of the supplied fuel file, cleaned and geocoded once, offline.
- Vehicle defaults from the brief: 500-mile range, 10 mpg, so a 50-gallon tank.
- Selectable fuel stop strategies and route preference, with a cost-minimizing default.

## Out of scope

- Live fuel prices, accounts, authentication, billing.
- Detour cost to reach a stop (reported as `off_route_miles`, not added to fuel used).
- Hours-of-service rules, weigh stations, tolls, multi-stop trips.
- A front end beyond the single map page.

## Functional requirements

| ID | Requirement |
| --- | --- |
| FR1 | **Inputs**: `start` and `finish` accept "City, ST", a 5-digit US ZIP code, a US street address or "lat,lng". Inputs outside the contiguous US (verified against a lower-48 polygon) get a 422. |
| FR2 | **Route**: the service fetches one driving route between the two points from a free routing API (zero calls for identical start/finish points or cached routes). |
| FR3 | **Stops**: the service picks corridor stations that minimize money spent (default strategy), never letting the tank run dry and never exceeding 500 miles between fills. |
| FR4 | **Quantities**: each stop shows its mile marker, price per gallon, gallons bought and cost, reconciling `gallons * price_per_gallon == cost` to cents. |
| FR5 | **Total**: the response shows total fuel cost, gallons bought and gallons used at 10 mpg. |
| FR6 | **Map**: the response carries the route `LineString`, a GeoJSON `FeatureCollection` (route plus start, finish and stop points) and a `map_url` to a Leaflet HTML map. |
| FR7 | **Infeasible and boundary trips**: when a gap between reachable stations exceeds 500 miles, or no station is within the start fill window for an empty start, the API answers 422 naming the gap and reason. Identical start/finish points return 200 with 0 stops and `$0.00`. |
| FR8 | **Data import**: one idempotent command imports the CSV; running it twice changes nothing. |
| FR9 | **Strategy**: an optional `strategy` parameter picks how stops are chosen (`cheapest` by default, `cheapest-exact`, `fewest-stops`). An unknown name gets a 400 listing the valid ones. The response names the strategy used. |
| FR10 | **Route preference**: an optional `route` parameter picks `recommended` (default for HGV), `fastest` or `shortest` (subject to live ORS verification on long HGV routes), still in one routing call. |

## Non-functional requirements

| Area | Target |
| --- | --- |
| Routing calls | 1 per uncached route; 0 when route or plan is cached (including switching strategies on the same trip); never more than 3 total external calls including street-address geocoding |
| Latency, cache hit | p95 under 50 ms |
| Latency, cache miss | p95 under 1.2 s; the planner's own work under 100 ms (`cheapest` is `O(n)` under 5 ms; `cheapest-exact` MILP under 50 ms) |
| Correctness | The greedy strategy's exact cost equals the continuous MILP solver's on random trips in tests |
| Setup | `make install seed run` gives a running API in under 5 minutes, with no services to start and no paid keys beyond a free ORS key |
| Code quality | ruff clean, type hints on public functions, coverage over 85% on planner and stations code |

## Acceptance criteria

- [ ] `GET /api/v1/route-plan?start=Chicago, IL&finish=Dallas, TX` returns 200 with at least one stop, a positive total, and every stop satisfying `round_cents(gallons * price_per_gallon) == cost`.
- [ ] A 300-mile trip returns one stop near the start buying about 30 gallons, and a total matching `gallons * price_per_gallon`.
- [ ] The same trip with `start_fuel_gallons=50` returns zero stops and `$0.00`.
- [ ] Identical start and finish (`Chicago, IL` to `Chicago, IL`) returns 200 with zero stops, `$0.00` and `routing_calls = 0`.
- [ ] New York to Los Angeles returns several stops, none more than 500 miles apart, in under 1.2 s cold.
- [ ] The same request again returns in under 50 ms with no routing call (`meta.cache = "hit"`, `meta.routing_calls = 0`).
- [ ] Tests prove the routing client is called once per uncached route and zero times when switching `strategy` or `start_fuel_gallons` on the same route.
- [ ] `strategy=fewest-stops` returns no more stops than `strategy=cheapest` for the same trip, and both are cached separately.
- [ ] `strategy=unknown` returns 400 naming the valid strategies.
- [ ] `map_url` opens a map with the route line and a marker per stop without making any routing call, and the response `geojson` loads cleanly in `geojson.io`.
- [ ] Both `"Toronto, ON"` and Toronto coordinates `"43.6532,-79.3832"` return 422 with a clear message.
