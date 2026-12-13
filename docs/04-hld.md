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
    S --> G[ChainGeocoder<br/>lat,lng · gazetteer · ORS]
    S --> K{Plan cache}
    S -->|1 call on a miss| ORS[OpenRouteService<br/>directions]
    S --> I[StationIndex<br/>KD-tree corridor]
    S --> R[Strategy registry]
    R --> F[FuelStrategy<br/>cheapest · cheapest-exact · fewest-stops]
    DB -.loaded once.-> I
  end
```

Only the router touches the network on a normal request. The geocoder calls out only for inputs the gazetteer cannot match, such as street addresses.

## Request flow

1. The view validates `start`, `finish`, `strategy`, `route` and `start_fuel_gallons`.
2. The geocoder resolves each place: "lat,lng" is parsed, "City, ST" is read from the local gazetteer, anything else falls back to the ORS geocoder restricted to the US.
3. The service builds a cache key from the resolved coordinates, route preference, strategy and its options, vehicle settings, starting fuel and the station data checksum. A hit returns the stored plan.
4. On a miss the router makes one ORS call with the truck profile and the route preference, and returns the geometry, distance and duration.
5. The station index densifies the route to a point every 0.5 mile, finds stations within the corridor with a KD-tree, and gives each a mile marker.
6. The strategy registry builds the requested strategy, which picks stops and gallons.
7. The service assembles the plan, caches it for 24 hours and returns it.
8. The map page calls the same service with the same inputs, so it reads the cached plan and renders it with Leaflet.

## Components

| Component | Responsibility | Built with |
| --- | --- | --- |
| API layer | Validate query params, throttle, serialize, map errors to problem+json | DRF 3.18 |
| RoutePlanService | Run the steps in order, own the cache key | Plain class with injected ports |
| Geocoder | Text or coordinates to a US point | Gazetteer lookup, ORS geocode fallback |
| Router | Start, finish and preference to geometry and distance | ORS adapter behind a `Router` protocol |
| StationIndex | Stations within the corridor, with mile markers | NumPy, SciPy `cKDTree` |
| Strategy registry | Map a strategy name and options to a `FuelStrategy` | A dict of factories |
| FuelStrategy | Stops and gallons for one objective | Pure Python, no Django imports |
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
| Map | GeoJSON in the response plus a Leaflet page | A static map image API |
| Strategies | Per-request choice through a registry | One optimizer fixed at startup |
| Caching | Django cache: locmem by default, Redis through `REDIS_URL` | Caching only the route geometry |
| Work model | Synchronous request | Celery or a job queue |

Check the current ORS free-plan quotas when creating the key and note them in the README.

## Caching

- **Key**: SHA-256 of start and finish coordinates rounded to 5 decimals, routing profile, route preference, strategy name and options, mpg, range, starting fuel and the station data checksum.
- **Value**: the serialized plan, with a 24-hour TTL.
- **Invalidation**: the station index computes a checksum of its ids, prices and coordinates when it loads. A re-import changes the checksum, so old plans stop matching without a flush.
- **Possible refinement**: cache the route separately from the plan, so switching strategy for the same trip costs no routing call. Not needed for the brief; noted for later.

## Latency budget (estimates, confirmed in Phase 6)

| Step | Cache miss | Cache hit |
| --- | --- | --- |
| Validate and geocode from the gazetteer | under 2 ms | under 2 ms |
| ORS directions call | 300 to 800 ms | skipped |
| Densify and KD-tree match | 10 to 40 ms | skipped |
| Strategy: `cheapest` | under 5 ms | skipped |
| Strategy: `cheapest-exact` | to be measured; target under 300 ms | skipped |
| Serialize, geometry simplified | 5 to 15 ms | under 5 ms |

## Failure handling

- ORS timeout of 5 seconds and one retry on a timeout, 502 or 503; after that the client gets 503.
- ORS 429 maps to 503 with `Retry-After`.
- DRF anonymous throttle at 60 requests a minute protects the routing quota.
- No reachable station within range: 422 naming the gap by mile markers.
- Unknown or non-US place: 422 naming the input.
- Unknown strategy or route preference: 400 listing the valid values.

## Scaling path (not built)

- The app holds no state, so more instances behind a load balancer add capacity; Redis shares the cache.
- Each instance builds its station index at startup; with live prices it would rebuild on a version signal.
- When the free routing quota binds, self-host OSRM or Valhalla on US OpenStreetMap data behind the same `Router` protocol.
- With live prices, ingestion becomes a scheduled job that writes dated price observations and bumps a price version.
