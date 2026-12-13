# 05 · Low-level design

Two Django apps (`stations`, `api`) around plain Python packages (`core`, `routing`, `planner`). The planner and geometry code import nothing from Django, the service depends only on protocols, and only adapters know about HTTP or the ORM.

## Repository layout

```text
fuel-route-optimizer/
  pyproject.toml            uv, ruff, mypy, pytest config
  Makefile                  install, seed, run, test, lint, check, docs-zip
  docker-compose.yml        optional: web, postgres, redis (Phase 8)
  README.md
  CLAUDE.md
  config/
    settings/base.py, local.py, test.py
    urls.py, wsgi.py
  data/
    fuel-prices.csv         supplied file, unchanged
    us_places.csv           trimmed Census gazetteer: name, state, lat, lng
    city_coordinates.csv    committed output of geocode_cities
  apps/
    core/
      geo.py                Coordinate, haversine, densify, unit vectors
      money.py              Decimal rounding helpers
    stations/               Django app
      models.py             City, TruckStop
      importer.py           parse, clean, upsert
      repository.py         StationRepository
      index.py              StationIndex
      management/commands/  import_fuel_prices.py, geocode_cities.py
    routing/
      ports.py              Router, Geocoder, Route, Place, RoutePreference
      ors.py                OrsRouter, OrsGeocoder
      gazetteer.py          GazetteerGeocoder
      chain.py              ChainGeocoder
      exceptions.py
    planner/
      domain.py             Vehicle, Station, StationOnRoute, FuelStop, FuelPlan
      strategies/
        base.py             FuelProblem, FuelStrategy, StrategyOptions
        greedy.py           GreedyCheapest
        exact.py            ExactCheapest
        fewest_stops.py     FewestStops
        registry.py         STRATEGIES, build_strategy
      service.py            RoutePlanService, PlanRequest, RoutePlan
      container.py          builds the service from settings
    api/                    Django app
      serializers.py, views.py, errors.py, urls.py
      templates/api/map.html
  tests/
    unit/, integration/
    fixtures/ors_chicago_dallas.json
  docs/                     this folder
```

## Dependency rule

- `core`, `routing/ports.py` and `planner` import only the standard library, NumPy and SciPy.
- `RoutePlanService` takes a `Router`, a `Geocoder`, a `StationIndex`, the strategy registry and a cache in its constructor; `container.py` is the one place that picks concrete classes.
- `api` calls the service and never touches models or adapters.

## Domain types

```python
@dataclass(frozen=True, slots=True)
class Coordinate:
    lat: float
    lng: float


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    point: Coordinate


class RoutePreference(StrEnum):
    FASTEST = "fastest"
    SHORTEST = "shortest"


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

## Swappable strategies

Two choices are independent and live at different layers:

```text
Route choice (Router layer)        route=fastest | shortest
Stop choice  (FuelStrategy layer)  strategy=cheapest | cheapest-exact | fewest-stops
```

Greedy and the exact solver are two algorithms for one objective (lowest cost). Fewest stops is a different objective. Shortest route is a router concern, not a fuel one. Keeping these apart keeps each interface small.

```python
@dataclass(frozen=True, slots=True)
class FuelProblem:
    stations: tuple[StationOnRoute, ...]
    distance_miles: float
    vehicle: Vehicle
    start_gallons: float
    start_fill_window_miles: float


@dataclass(frozen=True, slots=True)
class StrategyOptions:
    stop_penalty: Decimal = Decimal(0)


class FuelStrategy(Protocol):
    name: ClassVar[str]

    def plan(self, problem: FuelProblem) -> FuelPlan: ...


STRATEGIES: Mapping[str, Callable[[StrategyOptions], FuelStrategy]] = {
    GreedyCheapest.name: GreedyCheapest,
    ExactCheapest.name: ExactCheapest,
    FewestStops.name: FewestStops,
}


def build_strategy(name: str, options: StrategyOptions) -> FuelStrategy:
    try:
        return STRATEGIES[name](options)
    except KeyError:
        raise UnknownStrategy(name, sorted(STRATEGIES)) from None
```

- `FuelProblem` is one input object, so a new strategy that needs more input adds a field instead of changing every signature.
- `StrategyOptions` carries per-strategy settings; a strategy ignores the ones it does not use. `stop_penalty` is used by `cheapest-exact` only.
- Adding a strategy is one class and one registry line. The service, the API layer and the cache code do not change: the cache key already includes the strategy name and options.
- Every registered strategy runs through one shared contract test (see [08-engineering.md](08-engineering.md)).
- Algorithms are in [06-algorithms.md](06-algorithms.md).

## Ports and service

```python
class Router(Protocol):
    def route(
        self, start: Coordinate, finish: Coordinate, preference: RoutePreference
    ) -> Route: ...


class Geocoder(Protocol):
    def geocode(self, query: str) -> Place | None: ...


@dataclass(frozen=True, slots=True)
class PlanRequest:
    start: str
    finish: str
    vehicle: Vehicle
    start_gallons: float
    strategy: str = "cheapest"
    options: StrategyOptions = StrategyOptions()
    route_preference: RoutePreference = RoutePreference.FASTEST


class RoutePlanService:
    def plan(self, request: PlanRequest) -> PlanResult:
        strategy = build_strategy(request.strategy, request.options)
        start = self._resolve(request.start)
        finish = self._resolve(request.finish)
        key = self._cache_key(start, finish, request)
        if cached := self._cache.get(key):
            return PlanResult(cached, cache_hit=True)
        route = self._router.route(start.point, finish.point, request.route_preference)
        candidates = self._index.along(route, self._settings.corridor_miles)
        problem = FuelProblem(
            candidates,
            route.distance_miles,
            request.vehicle,
            request.start_gallons,
            self._settings.start_fill_window_miles,
        )
        plan = RoutePlan(start, finish, route, strategy.name, strategy.plan(problem))
        self._cache.set(key, plan, self._settings.cache_ttl_seconds)
        return PlanResult(plan, cache_hit=False)
```

The strategy is built before any I/O, so an unknown name fails fast without a routing call.

`ChainGeocoder` tries, in order: a "lat,lng" parser, `GazetteerGeocoder` (about 32,000 Census places in a dict keyed by normalized name and state), then `OrsGeocoder` restricted to `boundary.country=US`. Every result passes a contiguous-US bounding box check, or the service raises `OutsideServiceArea`.

## Matching stations to the route

1. Densify the route so no segment is longer than 0.5 mile, and compute cumulative miles with haversine (NumPy, vectorized).
2. Convert route points to 3D unit vectors and build a `cKDTree` on them for this request. A coast-to-coast route is about 6,000 points; the build takes a few milliseconds.
3. Keep stations inside the route's bounding box plus the corridor, then query the tree once per station with `distance_upper_bound` set to the corridor's chord length.
4. A hit gives the nearest route point: its cumulative mile is the station's mile marker, and the chord converts back to `off_route_miles`.
5. Scale mile markers so the last point equals the provider's `distance_miles`, then sort by mile.
6. Keep only the cheapest station per city: stations in one city share a point, so a pricier twin can never win.

The tree sits on the route, not on the stations, because one query per nearby station beats one radius query per route point.

## Data model

| Table | Columns | Keys and constraints |
| --- | --- | --- |
| `stations_city` | id, name, name\_key, state, lat, lng, geocode\_source | Unique (state, name\_key); lat and lng nullable until geocoded |
| `stations_truckstop` | opis\_id, name, address, city\_id, rack\_id, lat, lng, price, price\_observations, updated\_at | PK opis\_id (the OPIS natural key); FK city, protect on delete; check price > 0 |

Money columns are `NUMERIC(9,6)`; coordinates are double precision; `geocode_source` is a text choice of gazetteer, nominatim or manual.

- **Normalized**: city and state live in `stations_city`, so 3,808 cities are geocoded once instead of 6,626 stations, and a corrected city fixes every station in it.
- **Denormalized**: `truckstop.lat` and `truckstop.lng` copy the city's point, so the index loads from one table with no join, and a station can later take an exact exit coordinate without touching its city. The copy changes only inside the import transaction, so it cannot drift.
- **Kept simple**: the file is one undated snapshot, so a station holds one averaged price, with `price_observations` recording how many listings fed it. Price history tables wait until there are dated prices.

## Import pipeline

`import_fuel_prices <path>` runs in one transaction:

1. Read with `csv.DictReader`, trim and collapse whitespace, drop rows outside the 50 states and DC, drop exact duplicates.
2. Upsert cities by (state, name\_key), filling coordinates from `data/city_coordinates.csv` when present.
3. Group rows by opis\_id and average each station's prices.
4. Upsert truck stops by opis\_id with `bulk_create(update_conflicts=True)`, copying the city's coordinates.
5. Delete stations no longer in the file, so a second run of the same file changes nothing.

`geocode_cities` fills cities that lack coordinates: first the Census gazetteer after name normalization (drop suffixes such as city, town, village and CDP; expand St, Ft and Mt), then Nominatim at one request a second with `countrycodes=us`. It writes `data/city_coordinates.csv` so reviewers seed offline, and logs any city it could not place; stations in those cities stay out of the index.

## Station index lifecycle

- `container.py` builds the index lazily on the first request and keeps it for the life of the process; after a re-import, restart the server.
- The index holds parallel NumPy arrays (ids, unit vectors, prices) plus a tuple of `Station` objects and a checksum; about 6,600 rows build in well under a second.

## Errors

| Exception | HTTP | Problem type |
| --- | --- | --- |
| DRF validation error | 400 | `invalid-request` |
| `UnknownStrategy` | 400 | `unknown-strategy`, with `valid_strategies` |
| `LocationNotFound` | 422 | `location-not-found` |
| `OutsideServiceArea` | 422 | `outside-service-area` |
| `RouteNotFound` | 422 | `route-not-found` |
| `NoFeasiblePlan` | 422 | `no-feasible-plan`, with the gap's start and end miles |
| `RoutingUnavailable` | 503 | `routing-unavailable`, with `Retry-After` when ORS sent one |

All extend `DomainError`; one DRF exception handler in `api/errors.py` maps them to `application/problem+json`.

## Settings

| Env var | Default | Purpose |
| --- | --- | --- |
| `ORS_API_KEY` | none, required | OpenRouteService key |
| `ROUTING_PROFILE` | `driving-hgv` | ORS profile |
| `ROUTING_TIMEOUT_SECONDS` | 5 | Per-call timeout |
| `CORRIDOR_MILES` | 5 | Max distance from route to count a station |
| `DENSIFY_STEP_MILES` | 0.5 | Max gap between route points before matching |
| `START_FILL_WINDOW_MILES` | 50 | How far from the start the first fill may be |
| `VEHICLE_MPG` | 10 | Fuel economy |
| `VEHICLE_RANGE_MILES` | 500 | Range on a full tank |
| `PLAN_CACHE_TTL_SECONDS` | 86400 | Plan cache lifetime |
| `DATABASE_URL` | SQLite file | Postgres, for example in docker-compose |
| `REDIS_URL` | unset, locmem cache | Redis, for example in docker-compose |

## Patterns in use

| Principle or pattern | Where | Why |
| --- | --- | --- |
| Single responsibility | One job per module: geocode, route, match, plan fuel, present | Each piece tests alone |
| Strategy, open/closed | `FuelStrategy` and its registry; `Router`, `Geocoder` | New objectives or providers without editing the service |
| Registry, factory | `STRATEGIES`, `build_strategy` | Name to implementation in one place |
| Liskov | Every `Router` returns a `Route` in miles, whatever the provider's units | Adapters swap in tests and production |
| Interface segregation | Small protocols, no "MapService" god interface | Fakes stay one method long |
| Dependency inversion, composition root | Service depends on protocols; `container.py` wires concrete classes | Tests inject fakes, no monkeypatching |
| Adapter | `OrsRouter`, `OrsGeocoder` | ORS JSON stays out of the domain |
| Chain of responsibility | `ChainGeocoder` | Cheapest lookup first, network last |
| Repository | `StationRepository` | Index code never sees the ORM |
| Value objects | Frozen dataclasses | Safe to cache and share across threads |

**Left out on purpose (YAGNI)**: PostGIS, Celery, async views, authentication, multi-provider failover, GraphQL, a front-end build, microservices, price history tables, hot index reloads.
