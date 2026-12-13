# 04 · High-level design

A stateless Django service: it resolves both places locally, makes one routing call, matches stations along the route in memory, runs the chosen fuel strategy, and caches the finished plan.

## Architecture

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
    S --> G[ChainGeocoder<br/>lat,lng · gazetteer/ZCTA · Cached ORS]
    S --> K{Plan cache}
    S --> CR[CachedRouter]
    CR -->|1 call on route miss| ORS[OpenRouteService<br/>directions]
    S --> I[StationIndex<br/>KD-tree corridor]
    S --> R[Strategy registry]
    R --> F[FuelStrategy<br/>cheapest · cheapest-exact · fewest-stops]
    DB -.loaded once.-> I
  end
```

Only the router touches the network on a normal request. The geocoder calls out only for inputs the gazetteer cannot match, such as street addresses.

## Request flow

1. The view validates `start`, `finish`, `strategy`, `route`, `stop_penalty` and `start_fuel_gallons`.
2. The geocoder resolves each place: "lat,lng" is parsed, "City, ST" and 5-digit US ZIP codes are read from the local gazetteer/ZCTA files, and anything else falls back to a cached ORS geocoder restricted to the US. Every coordinate is checked against a simplified lower-48 US polygon.
3. If start and finish resolve to the same point (0 miles), the service returns an empty plan (`$0.00`, 0 stops, 0 routing calls) immediately.
4. The service builds a plan cache key from the resolved coordinates, route preference, strategy and its options, vehicle settings, starting fuel and the station data checksum. A hit returns the stored plan.
5. On a plan miss, `CachedRouter` checks the route cache keyed by `(start, finish, profile, route_preference)`. Only on a route miss does `OrsRouter` make one ORS call (`driving-hgv`, explicit 2,000 m snap radius) and return full-resolution geometry, distance and duration.
6. The station index densifies the full-resolution route to a point every 0.5 mile, finds stations within their effective corridor (base 5 miles plus Census city land-area radius for city-placed stations; 5 miles for exit-placed stations) with a KD-tree, and gives each a mile marker.
7. The strategy registry builds the requested strategy, which picks stops and gallons.
8. The service simplifies the output geometry with Douglas-Peucker (~100 m tolerance), assembles the plan (including a GeoJSON `FeatureCollection`), caches it for 24 hours and returns it.
9. The map page calls the same service with the same inputs, reading the cached plan and rendering the `FeatureCollection` with Leaflet.

## Components

| Component | Responsibility | Built with |
| --- | --- | --- |
| API layer | Validate query params, throttle, serialize, map errors to problem+json | DRF 3.18 |
| RoutePlanService | Run the steps in order, own the cache key | Plain class with injected ports |
| Geocoder | Text, ZIP or coordinates to a lower-48 US point | Gazetteer/ZCTA lookup, cached ORS fallback, polygon check |
| Router | Start, finish and preference to geometry and distance | `CachedRouter` wrapping `OrsRouter` behind a `Router` protocol |
| StationIndex | Stations within effective corridor, with mile markers | NumPy, SciPy `cKDTree` |
| Strategy registry | Map a strategy name and options to a `FuelStrategy` | A dict of factories |
| FuelStrategy | Stops and gallons for one objective | Pure Python (`cheapest`) and SciPy MILP (`cheapest-exact`, `fewest-stops`), no Django imports |
| Data layer | Cities and truck stops with one averaged price each | SQLite by default, Postgres through `DATABASE_URL` |
| Import pipeline | CSV to clean rows, cities to coordinates | Management commands |

## Key decisions

Each is recorded with context in [10-decisions.md](10-decisions.md).

| Decision | Choice | Rejected |
| --- | --- | --- |
| Routing API | OpenRouteService directions, `driving-hgv` | OSRM public demo (no uptime promise); Google and Mapbox (billing) |
| Spatial match | KD-tree over a densified route, in memory | PostGIS (setup weight with no gain at 6,600 rows); nested loops |
| Station coordinates | City point, geocoded once offline, seed file committed | Geocoding at request time; street geocoding of exit addresses |
| Input geocoding | Local gazetteer first | Always calling a geocoder (3 calls a request) |
| Map | GeoJSON `FeatureCollection` + route `LineString` plus a Leaflet page | A static map image API |
| Strategies | Per-request choice through a registry (`O(n)` greedy + exact MILP) | Discretized DP; one optimizer fixed at startup |
| Caching | Two-level Django cache (route cache + plan cache, plus geocode cache): locmem/file locally, Redis via `REDIS_URL` | Caching only the final plan (re-calls ORS on strategy switch) |
| Work model | Synchronous request | Celery or a job queue |

Check the current ORS free-plan quotas when creating the key and note them in the README.

## Caching

Two-level caching minimizes external API calls:

- **Route cache (`CachedRouter`)**: keyed by SHA-256 of start/finish coordinates (5 decimals), routing profile and route preference, with a 24-hour TTL. Switching `strategy`, `stop_penalty` or `start_fuel_gallons` for the same trip costs **zero** routing calls.
- **Geocode cache (`CachedGeocoder`)**: caches ORS fallback lookups for normalized street addresses (7-day TTL) so repeated addresses cost zero geocoding calls.
- **Plan cache**: keyed by SHA-256 of start/finish coordinates (5 decimals), routing profile, route preference, strategy name and options, mpg, range, starting fuel and the station data checksum, with a 24-hour TTL.
- **Invalidation**: the station index computes a checksum of its ids, prices and coordinates when it loads. A re-import changes the checksum, so old plans stop matching without a flush while the route cache remains valid.
- **Multi-worker note**: `LocMemCache` is per-process and intended for single-process local development (`runserver`). Multi-worker deployments (`gunicorn`) must use shared Redis (`REDIS_URL`) or a shared cache backend so `/route-plan` and `/route-plan/map` share cache state across workers.

## Latency budget (estimates, confirmed in Phase 6)

| Step | Cache miss | Cache hit |
| --- | --- | --- |
| Validate, geocode from gazetteer, polygon check | under 2 ms | under 2 ms |
| ORS directions call | 300 to 800 ms | skipped (also skipped on route cache hit) |
| Densify and KD-tree match | 10 to 40 ms | skipped |
| Strategy: `cheapest` (`O(n)` monotonic stack) | under 5 ms | skipped |
| Strategy: `cheapest-exact` / `fewest-stops` (`scipy.optimize.milp`) | under 50 ms | skipped |
| Simplify geometry (~100 m) and serialize | 5 to 15 ms | under 5 ms |

## Failure handling

- ORS timeout of 5 seconds and one retry on a timeout, 502 or 503 (never retry 4xx or 429); after that the client gets 503.
- ORS calls pass `radiuses: [2000, 2000]` so city internal points snap reliably to HGV-accessible roads rather than failing on the 350 m default.
- ORS distance-limit errors (hosted API caps routes at 6,000 km) map to 422 `route-not-found` with an explicit explanation.
- ORS 429 maps to 503 with `Retry-After`.
- DRF anonymous throttle at 60 requests a minute protects the routing quota.
- No reachable station within range or within the start fill window: 422 naming the gap and reason (`range_gap` or `no_station_near_start`).
- Unknown or non-contiguous-US place (including coordinates outside the lower-48 polygon): 422 naming the input.
- Unknown strategy or route preference: 400 listing the valid values.

## Scaling path (not built)

- The app holds no state, so more instances behind a load balancer add capacity; Redis shares the cache.
- Each instance builds its station index at startup; with live prices it would rebuild on a version signal.
- When the free routing quota binds, self-host OSRM or Valhalla on US OpenStreetMap data behind the same `Router` protocol.
- With live prices, ingestion becomes a scheduled job that writes dated price observations and bumps a price version.
