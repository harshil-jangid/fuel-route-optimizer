# 10 · Decision log

Short architecture decision records. Add a new entry rather than editing an accepted one; mark the old one superseded.

## D1 · OpenRouteService for routing

- **Status**: accepted, Dec 13 (amended Dec 13)
- **Context**: the brief requires a free routing API and as few calls as possible.
- **Decision**: ORS directions with the `driving-hgv` profile, default `recommended` preference, and explicit `radiuses: [2000, 2000]` so city internal points snap reliably to truck-accessible roads, behind a `Router` protocol.
- **Rejected**: OSRM public demo (no uptime promise, heavy use discouraged); Google and Mapbox (billing); ORS default 350 m snap radius (rejects city centroids in parks or `hgv=no` zones).
- **Consequences**: needs a free key; hosted ORS caps routes at 6,000 km (~3,728 miles) and free-plan quotas must be documented. Swappable for self-hosted OSRM/Valhalla later.

## D2 · City points with land-area corridor (and optional OSM exit coordinates)

- **Status**: accepted, Dec 13 (amended Dec 13)
- **Context**: the file has no coordinates, 96% of addresses are highway or exit descriptions that street geocoders cannot place, and major metros (Phoenix, Dallas, San Antonio) span 10–15 miles from their Census internal point to ring-road interstates.
- **Decision**: geocode the 3,808 cities once offline from the Census Gazetteer (including `ALAND_SQMI`) with a Nominatim fallback; expand each city-placed station's effective corridor by `min(sqrt(land_area_sqmi / pi), 10)` miles so large metros are not dropped. Optionally match the 58% exit-numbered rows against OSM `highway=motorway_junction` nodes offline for exact placement using the tight 5-mile corridor.
- **Rejected**: geocoding at request time (latency, call budget); rigid 5-mile city-centroid corridor (drops major-metro bypass stops); street geocoding of exit addresses.
- **Consequences**: large metros retain full station coverage without widening corridors for small towns.

## D3 · Truck starts empty, anchored at one start-window station without duplication

- **Status**: accepted, Dec 13 (amended Dec 13)
- **Context**: with a full-tank start, trips under 500 miles cost `$0`, which a reviewer may read as a bug; duplicating a start-window station at mile 0 and at its true mile breaks range math.
- **Decision**: default `start_fuel_gallons = 0` anchors the initial fill at the cheapest corridor station `s_0` within 50 miles and excludes `s_0` (and strictly dominated earlier stations) from later nodes. When `start_fuel_gallons > 0`, the start window is inactive and origin has `price = +inf` (sells nothing); `50` gives the full-tank reading.
- **Consequences**: `gallons_bought + start_gallons == gallons_used`, no station is ever duplicated, and trips with no station near an empty start return 422 with `reason="no_station_near_start"`.

## D4 · One averaged price per station

- **Status**: accepted, Dec 13
- **Context**: 487 stations appear with several prices and the file has no dates.
- **Decision**: store the average and the number of listings; no price history tables.
- **Rejected**: lowest (optimistic), highest (conservative), history tables (no dates to order them).

## D5 · Swappable fuel strategies with `O(n)` greedy and exact SciPy MILP

- **Status**: accepted, Dec 13 (amended Dec 13)
- **Context**: future goals such as fewest stops or least detour should not require changing the service, and an exact solver is needed both for `stop_penalty` and as a test oracle. A 0.1-gallon discretized DP is slow (`O(n · F²)`) and introduces cumulative rounding error that makes it disagree with continuous greedy.
- **Decision**: a `FuelStrategy` protocol taking one `FuelProblem`, a registry of named factories, `O(n)` monotonic-stack greedy for `cheapest`, and `scipy.optimize.milp` (HiGHS, already bundled in SciPy) for continuous-exact `cheapest-exact` and `fewest-stops`.
- **Rejected**: discretized 0.1-gallon DP (slow and inaccurate); one optimizer fixed at startup.
- **Consequences**: adding a strategy is one class and one registry line; exact strategies run in under 50 ms with zero discretization error.

## D6 · SQLite and in-memory cache by default

- **Status**: accepted, Dec 13; supersedes Postgres and Redis defaults in the original design pack
- **Context**: a reviewer should run the project from a fresh clone without starting services.
- **Decision**: SQLite and locmem by default for single-process local dev; Postgres (`psycopg[binary]`) and Redis (`redis`) wired as optional production backends in Phase 8 (`docker-compose.yml`).
- **Consequences**: multi-worker deployments must set `REDIS_URL` so `/route-plan` and `/route-plan/map` share cache across workers.

## D7 · Merge commits for pull requests

- **Status**: accepted, Dec 13
- **Context**: reviewers will read the commit history.
- **Decision**: one branch and PR per phase, merged with a merge commit so small commits stay visible.
- **Rejected**: squash merge (hides the work); direct commits to `main` (no review trail).

## D8 · Lower-48 US polygon check instead of bounding box

- **Status**: accepted, Dec 13
- **Context**: a rectangular bounding box for the contiguous US (`24.4..49.4°N, -125..-66.9°W`) falsely admits Toronto, Vancouver, Montreal, Ottawa and Tijuana.
- **Decision**: validate every resolved coordinate against a simplified contiguous-US polygon (`data/us_contiguous_boundary.json`) with pure-Python ray-casting (< 0.05 ms), in addition to `country_a == "USA"` on ORS geocode results.
- **Rejected**: rectangular bounding box (fails Toronto coordinate test); adding `shapely`/`GDAL` (heavy native dependency for a 15-line check).

## D9 · Two-level caching (`CachedRouter` + plan cache) and output simplification

- **Status**: accepted, Dec 13
- **Context**: comparing `strategy=cheapest` vs `strategy=fewest-stops` or varying `start_fuel_gallons` on the same trip should not make extra ORS calls, and raw coast-to-coast ORS polylines (~30,000 points, ~1.5 MB) slow down JSON clients.
- **Decision**: wrap `Router` with a `CachedRouter` decorator (and `OrsGeocoder` with `CachedGeocoder`) separate from the plan cache, and simplify output geometry via Douglas-Peucker (~100 m) after full-resolution KD-tree station matching.
- **Consequences**: strategy comparisons cost zero routing calls; JSON payloads shrink by >90% while spatial matching retains full road precision.
