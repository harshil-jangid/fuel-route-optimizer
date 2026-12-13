# 10 · Decision log

Short architecture decision records. Add a new entry rather than editing an accepted one; mark the old one superseded.

## D1 · OpenRouteService for routing

- **Status**: accepted, Dec 13
- **Context**: the brief requires a free routing API and as few calls as possible.
- **Decision**: ORS directions with the `driving-hgv` profile, one call per uncached request, behind a `Router` protocol.
- **Rejected**: OSRM public demo (no uptime promise, heavy use discouraged); Google and Mapbox (billing).
- **Consequences**: needs a free key; free-plan quotas must be checked and documented. Swappable for self-hosted OSRM later.

## D2 · Stations placed at their city's Census point

- **Status**: accepted, Dec 13; corridor width confirmed in Phase 2
- **Context**: the file has no coordinates, and 96% of addresses are highway or exit descriptions that street geocoders cannot place.
- **Decision**: geocode the 3,808 cities once, offline, from the Census Gazetteer with a Nominatim fallback; commit the result; count a station within 5 miles of the route.
- **Rejected**: geocoding at request time (latency, call budget); street geocoding of exit addresses (fails).
- **Consequences**: large cities carry placement error; exit coordinates from OpenStreetMap are the upgrade path.

## D3 · Truck starts empty, first fill near the start

- **Status**: accepted, Dec 13; supersedes the full-tank default in the original design pack
- **Context**: with a full-tank start, trips under 500 miles cost $0, which a reviewer may read as a bug.
- **Decision**: default `start_fuel_gallons = 0`; the origin buys at the cheapest corridor station within 50 miles; `start_fuel_gallons = 50` gives the full-tank reading.
- **Consequences**: the total equals the cost of all fuel burned. A trip with no station near the start returns 422.

## D4 · One averaged price per station

- **Status**: accepted, Dec 13
- **Context**: 487 stations appear with several prices and the file has no dates.
- **Decision**: store the average and the number of listings; no price history tables.
- **Rejected**: lowest (optimistic), highest (conservative), history tables (no dates to order them).

## D5 · Swappable fuel strategies chosen per request

- **Status**: accepted, Dec 13
- **Context**: future goals such as fewest stops or least detour should not require changing the service, and the exact solver is needed anyway as a test reference.
- **Decision**: a `FuelStrategy` protocol taking one `FuelProblem`, a registry of named factories, a `strategy` query parameter defaulting to `cheapest`, strategy name and options in the cache key and in `meta`. Route preference is a separate router-level parameter.
- **Consequences**: adding a strategy is one class and one registry line. Each strategy choice is cached separately, so comparing strategies for one trip costs one routing call each until a separate route cache is added.

## D6 · SQLite and in-memory cache by default

- **Status**: accepted, Dec 13; supersedes Postgres and Redis defaults in the original design pack
- **Context**: a reviewer should run the project from a fresh clone without starting services.
- **Decision**: SQLite and locmem by default; Postgres and Redis through `DATABASE_URL` and `REDIS_URL`; docker-compose optional.

## D7 · Merge commits for pull requests

- **Status**: accepted, Dec 13
- **Context**: reviewers will read the commit history.
- **Decision**: one branch and PR per phase, merged with a merge commit so small commits stay visible.
- **Rejected**: squash merge (hides the work); direct commits to `main` (no review trail).
