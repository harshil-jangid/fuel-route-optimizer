# Fuel route planner: design pack

Dec 13, 2026 · @Harshil Jangid

## Overview and build plan

The build is a Django 6.1 API that plans a US truck route, picks the cheapest fuel stops within a 500-mile range, and returns a map and the total fuel cost, with one routing call per uncached request. The plan below is about 11.5 hours over Sunday and Monday, submitting by 10 PM IST Monday, ahead of the cutoff at about 2:25 AM Tuesday, Dec 15.

### What the fuel file holds

| Fact | Value | Design consequence |
| --- | --- | --- |
| Rows | 8,151 | Small enough to hold in memory per process |
| Canadian rows (AB, BC, MB, NB, NS, ON, QC, SK, YT) | 620 | Dropped at import; the API serves the US only |
| Unique US stations (OPIS ID) | 6,626 | One truck stop row each |
| US station IDs listed more than once | 568, same rack ID, different prices | Kept as price observations; one current price per station |
| Exact duplicate rows | 26 | Dropped |
| Unique US city and state pairs | 3,808 | Geocode once per city, not per station |
| Coordinates | None; addresses read like "I-44, EXIT 283 & US-69" | Exit addresses geocode badly, so stations take their city's centroid |
| Price range | $2.687 to $6.399 per gallon | Stored to 6 decimals, shown to 3 |
| City names | Some carry trailing spaces | Trimmed and case-normalized at import |

### Task breakdown

Sunday, Dec 13 (about 5.5 h)

- [x] Review this pack and settle the open decisions below (45 min)
- [ ] Scaffold: uv, Django 6.1.4, DRF 3.18, split settings, ruff, pytest, Makefile; SQLite and locmem cache by default (45 min)
- [ ] Coverage spike first: match the 3,808 cities against the Census gazetteer and count corridor hits on 3 to 4 sample routes; settle the corridor width from the numbers (45 min)
- [ ] Data layer: models, migrations, `import_fuel_prices` command, importer tests (1.25 h)
- [ ] City geocoding: `geocode_cities` command, Nominatim fallback for gazetteer misses, commit the seed file (1 h)
- [ ] Geometry and station index: haversine, densify, KD-tree corridor match, tests (1.25 h)

Monday, Dec 14 (about 6 h)

- [ ] Optimizer: greedy cheapest-ahead planner, table-driven tests, DP reference check (1.25 h)
- [ ] Providers: OpenRouteService router, gazetteer geocoder, ORS geocoder fallback, recorded-fixture tests (1.25 h)
- [ ] Service, cache, API view, serializers, problem+json errors, Leaflet map page (1.5 h)
- [ ] API tests: one provider call per cache miss, zero per hit; timing check (45 min)
- [ ] README, Postman collection, final lint pass (45 min)
- [ ] Record the Loom (5 min max), then submit the GitHub link and Loom through the form in Spotter's mail (30 min)

### Open decisions

| Decision | Recommended | Alternative |
| --- | --- | --- |
| Starting fuel | Empty: the first fill is bought at the cheapest corridor station in the first 50 miles, so `total_fuel_cost` covers every gallon the trip burns and short trips never show $0 | Full tank via `start_fuel_gallons=50` (money spent at stops only) |
| Price for a station listed several times | Average of its observations | Lowest (optimistic) or highest (conservative) |
| Corridor width around the route | 5 miles, to absorb city-centroid error | 2 to 3 miles once stations have exact coordinates |
| Routing profile | ORS `driving-hgv` (truck rules, bridge heights) | `driving-car`, slightly faster routes |
| Database | SQLite by default so a fresh clone runs with no services; Postgres through `DATABASE_URL` | Postgres only |

## PRD

A dispatcher sends two US locations and gets back the route, where to fuel, how many gallons to buy at each stop and what the trip's fuel costs, fast enough to call interactively.

### Problem

Fuel is the largest variable cost of a truck trip, and diesel prices along an interstate vary by more than $1 a gallon. A planner that knows the route and every truck stop's price can choose stops that cut the bill without adding a call to a paid mapping service per decision.

### Users and use case

- **Dispatcher or developer**: calls the API from Postman or another service with a start and a finish, reads the stops and the cost, opens the map link.
- **Reviewer at Spotter**: runs the project from the README in under 5 minutes and checks correctness, speed, and code quality.

### In scope

- One endpoint that takes a start and a finish inside the USA and returns the route geometry, fuel stops, gallons and cost per stop, and the trip total.
- A map of the route with its stops, viewable in a browser, built from the same plan without a second routing call.
- Import of the supplied fuel price file, cleaned and geocoded once, offline.
- Vehicle defaults from the brief: 500-mile range, 10 miles per gallon (so a 50-gallon tank).

### Out of scope

- Live fuel prices, accounts, authentication, rate plans or billing.
- Detour cost for leaving the route to reach a stop (reported as `off_route_miles`, not added to fuel used).
- Hours-of-service rules, weigh stations, tolls, and multi-stop trips.
- A front-end app beyond the single map page.

### Functional requirements

1. **FR1 Inputs**: `start` and `finish` accept "City, ST", a full US address, or "lat,lng". Inputs outside the contiguous US are rejected with 422.
2. **FR2 Route**: the service fetches one driving route between the two points from a free routing API.
3. **FR3 Stops**: the service selects truck stops within the corridor that minimize money spent, never letting the tank run dry, respecting the 500-mile range.
4. **FR4 Quantities**: each stop shows its mile marker on the route, price per gallon, gallons bought and cost.
5. **FR5 Total**: the response shows total fuel cost, gallons bought, and gallons used at 10 mpg.
6. **FR6 Map**: the response carries the route and stops as GeoJSON and a `map_url` to an HTML map.
7. **FR7 Infeasible trips**: when some gap between stops exceeds 500 miles, the API answers 422 and names the gap.
8. **FR8 Data import**: one idempotent command imports the CSV; running it twice changes nothing.

### Non-functional requirements

| Area | Target |
| --- | --- |
| Routing calls | 1 per uncached request; 0 when cached; never more than 3 including a geocoding fallback |
| Latency, cache hit | p95 under 50 ms |
| Latency, cache miss | p95 under 1.2 s, of which the planner's own work is under 100 ms for a coast-to-coast route |
| Correctness | The optimizer's choice matches a brute-force check on random small cases in tests |
| Setup | `make install seed run` gives a running API in under 5 minutes with no services to start and no paid keys beyond a free ORS key |
| Code quality | ruff clean, type hints on public functions, test coverage over 85% on planner and stations code |

### Assumptions

- The truck starts empty and makes its first purchase at the cheapest corridor station within the first 50 miles; the miles before that stop are paid for by that purchase (open decision 1).
- A station's price is the average of its listed prices (open decision 2).
- A station sits at its city's centroid; a station within 5 miles of the route counts as on the route.
- Gallons can be bought in any amount up to the tank's free space.
- Prices are per gallon of diesel, in USD, and do not change during a trip.

### Acceptance criteria

- [ ] `GET /api/v1/route-plan?start=Chicago, IL&finish=Dallas, TX` returns 200 with at least one stop and a positive total.
- [ ] A 300-mile trip returns one stop near the start buying about 30 gallons, and a total near 30 gallons times that station's price.
- [ ] The same trip with `start_fuel_gallons=50` returns zero stops and $0.00.
- [ ] New York to Los Angeles returns several stops, none more than 500 miles apart, in under 1.2 s cold.
- [ ] The same request again returns in under 50 ms with no routing call, shown by `meta.cache = "hit"`.
- [ ] Tests prove the routing client is called exactly once per cache miss.
- [ ] `map_url` opens a map with the route line and a marker per stop.
- [ ] A start in Toronto returns 422 with a clear message.

## HLD

The service is a stateless Django app: it resolves both places locally, makes one routing call, matches stations along the route in memory, runs the optimizer, and caches the finished plan.

```mermaid
flowchart LR
  subgraph Offline["Offline, once"]
    CSV[fuel-prices.csv] --> IMP[import_fuel_prices]
    GAZ[Census gazetteer] --> GEO[geocode_cities]
    GEO --> SEED[city_coordinates.csv]
    SEED --> IMP
    IMP --> DB[(SQLite / Postgres)]
  end
  subgraph Request["Per request"]
    C[Client] --> V[API view]
    V --> S[RoutePlanService]
    S --> G[ChainGeocoder<br/>lat,lng · gazetteer · ORS]
    S --> K{Plan cache}
    S -->|1 call on a miss| ORS[OpenRouteService<br/>directions]
    S --> I[StationIndex<br/>KD-tree corridor]
    S --> O[GreedyOptimizer]
    DB -.loaded once.-> I
  end
```

Only the router touches the network on a normal request; the geocoder calls out only for inputs the gazetteer cannot match.

### Request flow

1. The view validates `start` and `finish`.
2. The geocoder resolves each input: "lat,lng" is parsed, "City, ST" is read from the local gazetteer, anything else falls back to the ORS geocoder restricted to the US.
3. The service builds a cache key from the resolved coordinates, vehicle settings and the station data checksum; a hit returns the stored plan at once.
4. On a miss the router makes one ORS `driving-hgv` call and returns the route geometry, distance and duration.
5. The station index densifies the route to a point every 0.5 mile, queries a KD-tree for stations within the corridor, and gives each one a mile marker.
6. The optimizer picks stops and gallons; the service assembles the plan, caches it for 24 hours and returns it.
7. The map page calls the same service with the same inputs, so it reads the cached plan and renders it with Leaflet.

### Components

| Component | Responsibility | Built with |
| --- | --- | --- |
| API layer | Parse and validate query params, throttle, serialize, map errors to problem+json | DRF 3.18 |
| RoutePlanService | Run the steps in order, own the cache key | Plain class with injected ports |
| Geocoder | Text or coordinates to a US point | Gazetteer lookup, ORS geocode fallback |
| Router | Start and finish to route geometry and distance | ORS adapter behind a `Router` protocol |
| StationIndex | Stations within the corridor, with mile markers | NumPy, SciPy `cKDTree` |
| FuelOptimizer | Stops and gallons that minimize cost | Pure Python, no Django imports |
| Data layer | Cities and truck stops with one averaged price each | SQLite by default, PostgreSQL through `DATABASE_URL`, Django ORM |
| Import pipeline | CSV to clean rows, cities to coordinates | Management commands |

### Key decisions

| Decision | Choice | Why | Rejected |
| --- | --- | --- | --- |
| Routing API | OpenRouteService directions, `driving-hgv` | Free key, truck profile, GeoJSON route in one call | OSRM public demo (no uptime promise, heavy use discouraged); Google and Mapbox (billing) |
| Spatial match | KD-tree over a densified route, in memory | About 6,600 stations fit in under 1 MB and query in milliseconds | PostGIS (setup weight with no gain at this size); a loop over every station and route point |
| Station coordinates | City centroid, geocoded once offline, seed file committed | Exit-style addresses do not geocode; reviewers run with no network calls for seeding | Geocoding at request time |
| Input geocoding | Local gazetteer first | "City, ST" inputs cost zero calls, keeping the budget at one | Always calling a geocoder, which makes 3 calls a request |
| Map | GeoJSON in the response plus a Leaflet HTML page | No extra API call or key; Postman shows the data, a browser shows the map | A static map image API |
| Caching | Django cache: locmem by default, Redis through `REDIS_URL` | Repeat requests skip the routing call | Caching the route geometry only |
| Work model | Synchronous request | The whole plan takes about a second | Celery or a job queue (YAGNI) |

Check the current ORS free-plan quotas when creating the key, and note them in the README.

### Caching

- **Key**: SHA-256 of start and finish coordinates rounded to 5 decimals, routing profile, mpg, range, starting fuel and the station data checksum.
- **Value**: the serialized plan, with a 24-hour TTL.
- **Invalidation**: the station index computes a checksum of its ids, prices and coordinates when it loads; a re-import changes the checksum, so old plans stop matching without a flush.

### Latency budget (estimates to confirm in testing)

| Step | Cache miss | Cache hit |
| --- | --- | --- |
| Validate and geocode from the gazetteer | under 2 ms | under 2 ms |
| ORS directions call | 300 to 800 ms | skipped |
| Densify and KD-tree match | 10 to 40 ms | skipped |
| Optimizer | under 5 ms | skipped |
| Serialize, geometry simplified | 5 to 15 ms | under 5 ms |

### Failure handling

- ORS timeout of 5 seconds and one retry on a timeout, 502 or 503; after that the client gets 503.
- ORS 429 maps to 503 with `Retry-After`.
- DRF anonymous throttle at 60 requests a minute protects the routing quota.
- No reachable station within range: 422 naming the gap by mile markers.
- Unknown or non-US place: 422 naming the input.

### Scaling path (not built now)

- The app holds no state, so more instances behind a load balancer add capacity; Redis shares the cache.
- Each instance builds its station index at startup; with live prices it would rebuild on a version signal.
- When the free routing quota binds, self-host OSRM or Valhalla on US OpenStreetMap data behind the same `Router` protocol.
- With live prices, ingestion becomes a scheduled job that writes dated price observations and bumps a price version.

## LLD

The code is two Django apps (`stations`, `api`) around plain Python packages (`core`, `routing`, `planner`): the planner and geometry code import nothing from Django, the service depends only on protocols, and only adapters know about HTTP or the ORM.

### Repository layout

```text
fuel-route-optimizer/
  pyproject.toml            uv, ruff, mypy, pytest config
  docker-compose.yml        optional: web, postgres, redis
  Makefile                  up, seed, test, lint
  README.md
  config/
    settings/base.py, local.py, test.py
    urls.py, wsgi.py
  data/
    fuel-prices.csv
    us_places.csv           trimmed Census gazetteer: name, state, lat, lng
    city_coordinates.csv    committed output of geocode_cities
  apps/
    core/
      geo.py                Coordinate, haversine, densify, unit vectors
      money.py              Decimal rounding helpers
    stations/
      models.py             City, TruckStop
      importer.py           parse, clean, upsert
      repository.py         StationRepository
      index.py              StationIndex, loaded once per process
      management/commands/  import_fuel_prices.py, geocode_cities.py
    routing/
      ports.py              Router, Geocoder, Route, Place
      ors.py                OrsRouter, OrsGeocoder
      gazetteer.py          GazetteerGeocoder
      chain.py              ChainGeocoder
      exceptions.py
    planner/
      domain.py             Vehicle, Station, StationOnRoute, FuelStop, FuelPlan
      optimizer.py          FuelOptimizer, GreedyOptimizer
      service.py            RoutePlanService, PlanRequest, RoutePlan
      container.py          builds the service from settings
    api/
      serializers.py, views.py, errors.py, urls.py
      templates/api/map.html
  tests/
    unit/, integration/
    fixtures/ors_chicago_dallas.json
```

### Dependency rule

- `core`, `planner.domain` and `planner.optimizer` import only the standard library, NumPy and SciPy.
- `RoutePlanService` takes `Router`, `Geocoder`, a `StationIndex`, `FuelOptimizer` and a cache in its constructor; `container.py` is the one place that picks concrete classes.
- `api` calls the service and never touches models or adapters.

### Domain types

```python
@dataclass(frozen=True, slots=True)
class Coordinate:
    lat: float
    lng: float


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    point: Coordinate


@dataclass(frozen=True, slots=True)
class Route:
    points: tuple[Coordinate, ...]
    distance_miles: float
    duration_seconds: float


@dataclass(frozen=True, slots=True)
class Vehicle:
    mpg: float = 10.0
    range_miles: float = 500.0

    @property
    def tank_gallons(self) -> float:
        return self.range_miles / self.mpg


@dataclass(frozen=True, slots=True)
class Station:
    id: int
    name: str
    address: str
    city: str
    state: str
    point: Coordinate
    price: Decimal


@dataclass(frozen=True, slots=True)
class StationOnRoute:
    station: Station
    mile: float
    off_route_miles: float


@dataclass(frozen=True, slots=True)
class FuelStop:
    stop: StationOnRoute
    gallons: Decimal
    cost: Decimal


@dataclass(frozen=True, slots=True)
class FuelPlan:
    stops: tuple[FuelStop, ...]
    gallons_bought: Decimal
    gallons_used: Decimal
    total_cost: Decimal
```

### Ports and service

```python
class Router(Protocol):
    def route(self, start: Coordinate, finish: Coordinate) -> Route: ...


class Geocoder(Protocol):
    def geocode(self, query: str) -> Place | None: ...


class FuelOptimizer(Protocol):
    def plan(
        self,
        stations: Sequence[StationOnRoute],
        distance_miles: float,
        vehicle: Vehicle,
        start_gallons: float,
    ) -> FuelPlan: ...


class RoutePlanService:
    def plan(self, request: PlanRequest) -> PlanResult:
        start = self._resolve(request.start)
        finish = self._resolve(request.finish)
        key = self._cache_key(start, finish, request)
        if cached := self._cache.get(key):
            return PlanResult(cached, cache_hit=True)
        route = self._router.route(start.point, finish.point)
        candidates = self._index.along(route, self._settings.corridor_miles)
        fuel = self._optimizer.plan(
            candidates, route.distance_miles, request.vehicle, request.start_gallons
        )
        plan = RoutePlan(start=start, finish=finish, route=route, fuel=fuel)
        self._cache.set(key, plan, self._settings.cache_ttl_seconds)
        return PlanResult(plan, cache_hit=False)
```

`ChainGeocoder` tries, in order: a "lat,lng" parser, `GazetteerGeocoder` (about 32,000 Census places held in a dict keyed by normalized name and state), then `OrsGeocoder` restricted to `boundary.country=US`. Every result passes a contiguous-US bounding box check, or the service raises `OutsideServiceArea`.

### Matching stations to the route

1. Densify the route so no segment is longer than 0.5 mile, and compute cumulative miles with haversine (NumPy, vectorized).
2. Convert route points to 3D unit vectors and build a `cKDTree` on them for this request (a coast-to-coast route is about 6,000 points; the build takes a few milliseconds).
3. Keep stations inside the route's bounding box plus the corridor, then query the tree once per station with `distance_upper_bound` set to the corridor's chord length.
4. A hit gives the nearest route point: its cumulative mile is the station's mile marker, and the chord converts back to `off_route_miles`.
5. Scale mile markers so the last point equals the provider's `distance_miles`, then sort by mile.
6. Keep only the cheapest station per city: stations in one city share a centroid, so a pricier twin can never win.

The tree sits on the route, not on the stations, because one query per nearby station beats one radius query per route point.

### Optimizer: greedy cheapest-ahead

The planner walks the route as a list of nodes: the origin, each candidate station by mile, and the destination priced at $0 so the truck arrives near empty. At each node it looks at the nodes it could reach on a full tank.

The origin sells fuel at the price of the cheapest candidate within `START_FILL_WINDOW_MILES` (50) of the start, and a purchase there is reported as a stop at that station. This models leaving empty and filling up on the way out of town: every gallon the trip burns is bought, so `gallons_bought` equals `gallons_used` and short trips never cost $0. With `start_fuel_gallons` above zero the origin still sells at that price, and the greedy rule buys there only when it pays. No candidate in the window and too little starting fuel to reach the first station raises `NoFeasiblePlan` at mile 0.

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

- This is the standard optimal strategy for one fixed route with buy-any-amount pricing: fill only as far as the next cheaper station, or fill up when you are at the cheapest station within range.
- Cost is O(n · k) for n candidates and k stations per 500-mile window; after the per-city cut that is a few hundred thousand comparisons at most, well inside the 100 ms budget. A next-cheaper stack and a sparse table would make it O(n log n) if profiling ever asks.
- Gallons are computed as floats and stored as `Decimal` to 3 places; each stop's cost is rounded half-up to cents, and the total is the sum of the rounded stop costs, so the lines always add up.
- A property test compares the greedy cost with a dynamic program over whole gallons at whole-mile stations on random small routes. Brute force over subsets of stops is not enough, because the gallons bought at each stop are part of the answer.

### Data model

| Table | Columns | Keys and constraints |
| --- | --- | --- |
| `stations_city` | id, name, name\_key, state, lat, lng, geocode\_source | Unique (state, name\_key); lat and lng nullable until geocoded |
| `stations_truckstop` | opis\_id, name, address, city\_id, rack\_id, lat, lng, price, price\_observations, updated\_at | PK opis\_id (the OPIS natural key); FK city, protect on delete; check price > 0 |

Money columns are `NUMERIC(9,6)`; coordinates are double precision; `geocode_source` is a text choice of gazetteer, nominatim or manual.

**Normalized on purpose**

- City and state live in `stations_city`, so 3,808 cities are geocoded once instead of 6,626 stations, and a corrected city fixes every station in it.

**Kept simple on purpose**

- The file is one undated snapshot, so a station holds one price: the average of its listings, with `price_observations` recording how many there were. Listings for one station differ by $0.10 at the median and $0.90 at most; the average is the honest middle when the file gives no way to tell which listing is current. Price history tables wait until there are dated prices.

**Denormalized on purpose**

- `truckstop.lat` and `truckstop.lng` copy the city's centroid, so the index loads from one table with no join, and a station can later take an exact address coordinate without touching its city.
- The coordinate copy changes only inside the import transaction, the one writer, so it cannot drift.

### Import pipeline

`import_fuel_prices <path>` runs in one transaction:

1. Read with `csv.DictReader`, trim and collapse whitespace, drop rows outside the 50 states and DC, drop exact duplicates.
2. Upsert cities by (state, name\_key), filling coordinates from `data/city_coordinates.csv` when present.
3. Group rows by opis\_id and average each station's prices.
4. Upsert truck stops by opis\_id with `bulk_create(update_conflicts=True)`, copying the city's coordinates.
5. Delete stations no longer in the file, so a second run of the same file changes nothing.

`geocode_cities` fills cities that still lack coordinates: first the Census gazetteer after name normalization (drop suffixes such as city, town, village and CDP; expand St, Ft and Mt), then Nominatim at one request a second with `countrycodes=us`. It writes `data/city_coordinates.csv` so reviewers seed offline, and logs any city it could not place; stations in those cities stay out of the index.

### Station index lifecycle

- `container.py` builds the index lazily on the first request and keeps it for the life of the process; after a re-import, restart the server.
- The index holds parallel NumPy arrays (ids, unit vectors, prices) plus a tuple of `Station` objects; about 6,600 rows build in well under a second.

### Errors

| Exception | HTTP | Problem type |
| --- | --- | --- |
| DRF validation error | 400 | `invalid-request` |
| `LocationNotFound` | 422 | `location-not-found` |
| `OutsideServiceArea` | 422 | `outside-service-area` |
| `RouteNotFound` | 422 | `route-not-found` |
| `NoFeasiblePlan` | 422 | `no-feasible-plan`, with the gap's start and end miles |
| `RoutingUnavailable` | 503 | `routing-unavailable`, with `Retry-After` when ORS sent one |

All extend `DomainError`; one DRF exception handler in `api/errors.py` maps them to `application/problem+json`.

### Settings

| Env var | Default | Purpose |
| --- | --- | --- |
| `ORS_API_KEY` | none, required | OpenRouteService key |
| `ROUTING_PROFILE` | `driving-hgv` | ORS profile |
| `ROUTING_TIMEOUT_SECONDS` | 5 | Per-call timeout |
| `CORRIDOR_MILES` | 5 | Max distance from route to count a station |
| `DENSIFY_STEP_MILES` | 0.5 | Max gap between route points before matching |
| `VEHICLE_MPG` | 10 | Fuel economy |
| `VEHICLE_RANGE_MILES` | 500 | Range on a full tank |
| `PLAN_CACHE_TTL_SECONDS` | 86400 | Plan cache lifetime |
| `START_FILL_WINDOW_MILES` | 50 | How far from the start the first fill may be |
| `DATABASE_URL` | SQLite file | Postgres, for example in docker-compose |
| `REDIS_URL` | unset, locmem cache | Redis, for example in docker-compose |

### Patterns and principles in use

| Principle or pattern | Where | Why |
| --- | --- | --- |
| Single responsibility | One job per module: geocode, route, match, optimize, present | Each piece tests alone |
| Open/closed, Strategy | `Router`, `Geocoder`, `FuelOptimizer` protocols | Add OSRM or a new pricing rule without editing the service |
| Liskov | Every `Router` returns a `Route` in miles, whatever the provider's units | Adapters are swappable in tests and production |
| Interface segregation | Separate small protocols, no "MapService" god interface | Fakes stay one method long |
| Dependency inversion, composition root | Service depends on protocols; `container.py` wires concrete classes | Tests inject fakes, no monkeypatching |
| Adapter | `OrsRouter`, `OrsGeocoder` | ORS JSON stays out of the domain |
| Chain of responsibility | `ChainGeocoder` | Cheapest lookup first, network last |
| Repository | `StationRepository` | Index code never sees the ORM |
| Value objects | Frozen dataclasses | Safe to cache and share across threads |

**Left out on purpose (YAGNI)**: PostGIS, Celery, async views, authentication, multi-provider failover, GraphQL, a front-end build, microservices, price history tables, and hot index reloads.

## API spec

One GET endpoint returns the whole plan; a second serves the map from the cached plan, and a health check reports the index. The full OpenAPI 3.1 spec is below and in `docs/openapi.yaml`.

| Method and path | Purpose | Main responses |
| --- | --- | --- |
| `GET /api/v1/route-plan?start=&finish=` | Route, stops, gallons, cost, map link | 200, 400, 422, 429, 503 |
| `GET /api/v1/route-plan/map?start=&finish=` | Leaflet map of the same plan | 200 HTML, 422 |
| `GET /healthz` | Database up, stations indexed, data checksum | 200 |

Design notes:

- GET with query params makes the plan cacheable, bookmarkable and easy to show in Postman.
- Money and gallons are strings with fixed decimals, so no client sees float noise such as 131.89999.
- Geometry is GeoJSON in \[lng, lat\] order, so Leaflet, Mapbox and geojson.io read it unchanged.
- `meta.routing_calls` and the `X-Cache` header let the Loom show the one-call rule directly.
- Errors follow RFC 9457 problem details, with extra fields such as `gap_start_mile` where they help.
- `start_fuel_gallons` is optional and defaults to 0, an empty tank filled near the start; 50 gives the full-tank reading of the brief.

```yaml
openapi: 3.1.0
info:
  title: Fuel Route Planner API
  version: 1.0.0
  description: >
    Plans a US truck route and the cheapest fuel stops for a vehicle with a
    500-mile range at 10 miles per gallon.
servers:
  - url: http://localhost:8000
paths:
  /api/v1/route-plan:
    get:
      operationId: getRoutePlan
      summary: Plan a route with cost-optimal fuel stops
      parameters:
        - $ref: '#/components/parameters/Start'
        - $ref: '#/components/parameters/Finish'
        - name: start_fuel_gallons
          in: query
          required: false
          description: >
            Fuel in the tank at the start. Defaults to 0: the truck leaves empty
            and buys its first fuel at the cheapest station near the start.
          schema:
            type: number
            minimum: 0
            maximum: 50
            default: 0
      responses:
        '200':
          description: Route, fuel stops and total cost
          headers:
            X-Cache:
              description: HIT when the plan came from the cache, MISS otherwise
              schema:
                type: string
                enum: [HIT, MISS]
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/RoutePlan'
              examples:
                chicagoToDallas:
                  $ref: '#/components/examples/ChicagoToDallas'
        '400':
          $ref: '#/components/responses/Problem'
        '422':
          $ref: '#/components/responses/Problem'
        '429':
          $ref: '#/components/responses/Problem'
        '503':
          $ref: '#/components/responses/Problem'
  /api/v1/route-plan/map:
    get:
      operationId: getRoutePlanMap
      summary: HTML map of the same plan
      description: Reads the cached plan for the same inputs; makes no routing call on a cache hit.
      parameters:
        - $ref: '#/components/parameters/Start'
        - $ref: '#/components/parameters/Finish'
      responses:
        '200':
          description: Leaflet page with the route line and a marker per stop
          content:
            text/html:
              schema:
                type: string
        '422':
          $ref: '#/components/responses/Problem'
  /healthz:
    get:
      operationId: health
      summary: Liveness and readiness
      responses:
        '200':
          description: Database reachable and station index loaded
          content:
            application/json:
              schema:
                type: object
                required: [status, stations_indexed, data_checksum]
                properties:
                  status:
                    type: string
                    enum: [ok]
                  stations_indexed:
                    type: integer
                  data_checksum:
                    type: string
components:
  parameters:
    Start:
      name: start
      in: query
      required: true
      description: '"City, ST", a US street address, or "lat,lng".'
      schema:
        type: string
        minLength: 2
        maxLength: 200
      examples:
        city:
          value: Chicago, IL
        coordinates:
          value: 41.8781,-87.6298
    Finish:
      name: finish
      in: query
      required: true
      description: '"City, ST", a US street address, or "lat,lng".'
      schema:
        type: string
        minLength: 2
        maxLength: 200
      examples:
        city:
          value: Dallas, TX
  responses:
    Problem:
      description: Error in RFC 9457 problem details format
      content:
        application/problem+json:
          schema:
            $ref: '#/components/schemas/Problem'
  schemas:
    Point:
      type: object
      required: [lat, lng]
      properties:
        lat:
          type: number
          format: double
        lng:
          type: number
          format: double
    Place:
      type: object
      required: [query, label, point]
      properties:
        query:
          type: string
        label:
          type: string
        point:
          $ref: '#/components/schemas/Point'
    LineString:
      type: object
      required: [type, coordinates]
      properties:
        type:
          type: string
          const: LineString
        coordinates:
          type: array
          description: '[lng, lat] pairs, simplified to about 100 m'
          items:
            type: array
            minItems: 2
            maxItems: 2
            items:
              type: number
    Route:
      type: object
      required: [distance_miles, duration_hours, geometry]
      properties:
        distance_miles:
          type: number
        duration_hours:
          type: number
        geometry:
          $ref: '#/components/schemas/LineString'
    FuelStop:
      type: object
      required:
        [sequence, truck_stop_id, name, address, city, state, point, mile_marker,
         off_route_miles, price_per_gallon, gallons, cost]
      properties:
        sequence:
          type: integer
          minimum: 1
        truck_stop_id:
          type: integer
          description: OPIS truck stop ID
        name:
          type: string
        address:
          type: string
        city:
          type: string
        state:
          type: string
          pattern: '^[A-Z]{2}$'
        point:
          $ref: '#/components/schemas/Point'
        mile_marker:
          type: number
          description: Miles from the start along the route
        off_route_miles:
          type: number
        price_per_gallon:
          type: string
          description: USD, 3 decimals
          examples: ['3.059']
        gallons:
          type: string
          description: Gallons bought here, 3 decimals
          examples: ['43.120']
        cost:
          type: string
          description: USD, 2 decimals
          examples: ['131.90']
    Summary:
      type: object
      required:
        [total_fuel_cost, gallons_bought, gallons_used, stops_count, mpg, range_miles,
         start_fuel_gallons]
      properties:
        total_fuel_cost:
          type: string
          description: USD, sum of stop costs
        gallons_bought:
          type: string
        gallons_used:
          type: string
          description: Route distance divided by mpg
        stops_count:
          type: integer
        mpg:
          type: number
        range_miles:
          type: number
        start_fuel_gallons:
          type: number
    Meta:
      type: object
      required: [cache, routing_calls, routing_provider, data_checksum, took_ms]
      properties:
        cache:
          type: string
          enum: [hit, miss]
        routing_calls:
          type: integer
          minimum: 0
          maximum: 3
        routing_provider:
          type: string
          examples: [openrouteservice]
        data_checksum:
          type: string
        took_ms:
          type: integer
    RoutePlan:
      type: object
      required: [start, finish, route, fuel_stops, summary, map_url, meta]
      properties:
        start:
          $ref: '#/components/schemas/Place'
        finish:
          $ref: '#/components/schemas/Place'
        route:
          $ref: '#/components/schemas/Route'
        fuel_stops:
          type: array
          items:
            $ref: '#/components/schemas/FuelStop'
        summary:
          $ref: '#/components/schemas/Summary'
        map_url:
          type: string
          format: uri
        meta:
          $ref: '#/components/schemas/Meta'
    Problem:
      type: object
      required: [type, title, status]
      properties:
        type:
          type: string
          examples: [/problems/no-feasible-plan]
        title:
          type: string
        status:
          type: integer
        detail:
          type: string
        gap_start_mile:
          type: number
        gap_end_mile:
          type: number
        retry_after_seconds:
          type: integer
  examples:
    ChicagoToDallas:
      summary: Shape only; numbers are placeholders, not real results
      value:
        start:
          query: Chicago, IL
          label: Chicago, IL
          point: {lat: 41.8781, lng: -87.6298}
        finish:
          query: Dallas, TX
          label: Dallas, TX
          point: {lat: 32.7767, lng: -96.797}
        route:
          distance_miles: 967.4
          duration_hours: 14.6
          geometry:
            type: LineString
            coordinates: [[-87.6298, 41.8781], [-96.797, 32.7767]]
        fuel_stops:
          - sequence: 1
            truck_stop_id: 12345
            name: EXAMPLE TRAVEL CENTER
            address: I-44, EXIT 100
            city: Example
            state: MO
            point: {lat: 37.0, lng: -93.0}
            mile_marker: 480.5
            off_route_miles: 1.4
            price_per_gallon: '3.059'
            gallons: '46.740'
            cost: '142.98'
        summary:
          total_fuel_cost: '142.98'
          gallons_bought: '96.740'
          gallons_used: '96.740'
          stops_count: 2
          mpg: 10
          range_miles: 500
          start_fuel_gallons: 0
        map_url: http://localhost:8000/api/v1/route-plan/map?start=Chicago%2C%20IL&finish=Dallas%2C%20TX
        meta:
          cache: miss
          routing_calls: 1
          routing_provider: openrouteservice
          data_checksum: 3f9a2c1e
          took_ms: 640
```

## Standards, tests and delivery

The code should read like a careful senior engineer wrote it: small typed functions, names that explain themselves, and comments only where the code cannot say why.

### Coding standards

- Python 3.13, Django 6.1.4, DRF 3.18, dependencies locked with uv.
- ruff for lint and format (rule sets E, F, I, B, UP, SIM, N, RUF, DJ), line length 100; mypy strict on `core` and `planner`.
- Type hints on every public function; frozen dataclasses for values; no loose dicts across layers.
- Functions short enough to read at a glance, one level of abstraction each.
- Comments only for a reason the code cannot state, such as the chord-distance conversion; no docstrings that repeat a name, no commented-out code, no TODOs.
- `Decimal` for money at every boundary; floats only for geometry and gallons inside the optimizer.
- Tunables live in settings and are read once in `container.py`; no magic numbers in logic.
- Failures raise typed exceptions; no bare `except`, no `None` returned where an exception carries the reason.
- One structured log line per request: route miles, candidates, stops, cache hit, took\_ms.
- Small commits with imperative subjects, such as "Add greedy fuel optimizer", each one green.

### Signs of AI slop to strip before submitting

- Comments that narrate the next line, banner comments, emoji, docstrings that start "This function".
- One-method wrapper classes that only forward a call.
- Unused settings, files or abstractions; placeholder tests.
- Broad try/except that hides errors; checks for states that cannot happen.
- README claims the code does not back up.

### Test plan

| Layer | What it proves | Tools |
| --- | --- | --- |
| Geometry | Haversine within 0.5% on known city pairs, densify step limit, chord conversion | pytest |
| Optimizer cases | Cheaper station ahead, fill-up case, destination in range, equal prices, infeasible gap, empty start, full start, no station near the start | `pytest.mark.parametrize` |
| Optimizer property | Greedy cost equals a whole-gallon dynamic program's minimum on 200 seeded random small routes | pytest |
| Station index | A station 3 miles off the route matches with the right mile marker; one 8 miles off does not; the per-city cut keeps the cheapest | pytest, synthetic route |
| Importer | Canadian rows dropped, repeated stations averaged, second run changes nothing, whitespace trimmed | pytest-django |
| ORS adapter | Recorded response maps to a `Route` in miles; timeout and 429 map to `RoutingUnavailable` | respx |
| API | Response matches the OpenAPI schema; router called once on a miss, zero times on a hit; each 422 case | DRF test client, fake router |

Targets: 85% coverage on `planner` and `stations`, and `make test` under 10 seconds with no network.

### README outline

1. One paragraph on what it does and the one-call rule.
2. Quick start: free ORS key, `cp .env.example .env`, `make install seed run`, one curl line; docker-compose as an option.
3. Example request and a trimmed response.
4. How it works, with the architecture picture.
5. Assumptions and trade-offs: empty start with the first fill near the origin, average price, city centroids, corridor width, detours not costed.
6. Measured cold and cached timings.
7. Running tests and linters.
8. Next steps: exact station coordinates, self-hosted OSRM, live prices.

### Loom plan (5 minutes)

| Time | Show | Say |
| --- | --- | --- |
| 0:00 to 0:30 | README top | The problem and the one routing call per request |
| 0:30 to 1:45 | Postman: Chicago to Dallas, then New York to Los Angeles | Stops, gallons and total; `meta` shows 1 routing call and the timing |
| 1:45 to 2:15 | The same request again | `X-Cache: HIT`, milliseconds, zero calls |
| 2:15 to 2:45 | `map_url` in a browser | Route line and stop markers |
| 2:45 to 4:15 | `service.py`, `optimizer.py`, `index.py` | The flow, the greedy rule and why it is optimal, the KD-tree corridor |
| 4:15 to 4:45 | `models.py` and the importer | Normalized cities, denormalized coordinates, averaged duplicate prices |
| 4:45 to 5:00 | Test run | Green suite and what comes next |

Rehearse once, open every window first, record in one take.

### Submission checklist

- [ ] README quick start tested from a fresh clone
- [ ] `.env.example` present and no key committed
- [ ] Postman collection in `docs/`
- [ ] Loom under 5 minutes, viewable by anyone with the link
- [ ] GitHub and Loom links entered in the questions form linked from Spotter's mail, before about 2:25 AM IST Tuesday, Dec 15

### CLAUDE.md for the build

```markdown
# Fuel route planner

Read docs/design.md and docs/openapi.yaml before changing code.

## Rules
- Python 3.13, Django 6.1, DRF 3.18. Manage dependencies with uv.
- core/, routing/ports.py and planner/ never import Django.
- Services depend on the protocols in routing/ports.py and planner/optimizer.py.
  Wire concrete classes only in planner/container.py.
- Money is Decimal: 2 places for cost, 3 for price and gallons, ROUND_HALF_UP.
- No comments that restate code, no docstrings on private functions,
  no commented-out code, no TODOs.
- Short functions, full type hints, frozen dataclasses for values.
- Every change ships with tests. The suite runs offline (respx for HTTP).
- Run `make lint test` before calling a task done.
- Ask before adding a dependency that is not in pyproject.toml.
```
