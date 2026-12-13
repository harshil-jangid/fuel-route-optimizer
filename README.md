# Fuel Route Optimizer

Django 6.1 / DRF 3.18 API that takes a start and finish location in the contiguous United States and returns the driving route, cost-optimal fuel stops for a 500-mile / 10 MPG vehicle, total fuel cost, a GeoJSON `FeatureCollection`, and an interactive Leaflet map — making **at most one routing API call per uncached route** (and **zero** calls on plan cache hits, map views, or strategy switches).

Full architecture, data profile, algorithm proofs, decision log and OpenAPI 3.1 contract live in [docs/](docs/README.md) and [docs/openapi.yaml](docs/openapi.yaml). A ready-to-import Postman collection is at [docs/fuel-route-optimizer.postman_collection.json](docs/fuel-route-optimizer.postman_collection.json).

---

## Quick Start (< 5 Minutes, No External DB or Broker Required)

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env      # add a free HeiGIT / OpenRouteService key from https://account.heigit.org/
make install seed run     # installs deps, runs migrations, seeds all 6,626 US stations offline, starts server
```

Verify the server and try a route:

```bash
curl -s http://localhost:8000/healthz
curl -s "http://localhost:8000/api/v1/route-plan?start=Chicago,%20IL&finish=Dallas,%20TX" | python3 -m json.tool
```

Open the returned `map_url` in any browser to view the interactive Leaflet map with clickable fuel stops (zero extra routing calls).

---

## Example Request & Trimmed Response

```http
GET /api/v1/route-plan?start=Chicago,%20IL&finish=Dallas,%20TX
```

```json
{
  "start": {"query": "Chicago, IL", "label": "Chicago, IL", "point": {"lat": 41.83755, "lng": -87.68664}},
  "finish": {"query": "Dallas, TX", "label": "Dallas, TX", "point": {"lat": 32.7935, "lng": -96.7667}},
  "route": {
    "distance_miles": 922.2,
    "duration_hours": 17.45,
    "geometry": {"type": "LineString", "coordinates": [[-87.68664, 41.83755], "...499 simplified pts..."]}
  },
  "geojson": {"type": "FeatureCollection", "features": ["...route + start + 4 stops + finish..."]},
  "fuel_stops": [
    {
      "sequence": 1, "name": "Shell", "city": "Minooka", "state": "IL",
      "mile_marker": 42.6, "off_route_miles": 4.6,
      "price_per_gallon": "3.199", "gallons": "29.446", "cost": "94.20"
    },
    {
      "sequence": 2, "name": "QUIKTRIP #605", "city": "Saint Louis", "state": "MO",
      "mile_marker": 294.5, "off_route_miles": 1.3,
      "price_per_gallon": "2.899", "gallons": "50.000", "cost": "144.95"
    },
    {
      "sequence": 3, "name": "RAPID ROBERTS #122", "city": "Joplin", "state": "MO",
      "mile_marker": 574.2, "off_route_miles": 2.1,
      "price_per_gallon": "2.899", "gallons": "11.147", "cost": "32.32"
    },
    {
      "sequence": 4, "name": "EXXON - Pilot #1293", "city": "Garland", "state": "TX",
      "mile_marker": 905.9, "off_route_miles": 6.6,
      "price_per_gallon": "2.842", "gallons": "1.630", "cost": "4.63"
    }
  ],
  "summary": {
    "total_fuel_cost": "276.10",
    "gallons_bought": "92.223",
    "gallons_used": "92.220",
    "stops_count": 4,
    "mpg": 10.0,
    "range_miles": 500.0,
    "start_fuel_gallons": 0.0
  },
  "map_url": "http://localhost:8000/api/v1/route-plan/map?start=Chicago%2C+IL&finish=Dallas%2C+TX",
  "meta": {
    "cache": "miss", "routing_calls": 1, "geocoding_calls": 0,
    "routing_provider": "openrouteservice", "strategy": "cheapest",
    "route_preference": "recommended", "data_checksum": "9801b17d5e46", "took_ms": 1387
  }
}
```

---

## How It Works

```text
OFFLINE (`make seed`)
  fuel-prices.csv (8,151 rows) ─▶ drop 620 Canadian + 26 exact dupes, avg 487 multi-price OPIS IDs
  city_coordinates.csv (3,807 US cities, 100% coverage via Census Gazetteer + Nominatim)
       └─▶ SQLite/Postgres (6,626 US truck stops) ─▶ lazy-loaded into StationIndex (3D unit vectors)

PER REQUEST (`GET /api/v1/route-plan`)
  1. Validate params + build FuelStrategy (fails fast with 400 on unknown strategy)
  2. ChainGeocoder: "lat,lng" ─▶ local Census Gazetteer / 5-digit ZCTA (0 calls) ─▶ Cached Pelias fallback
     + lower-48 US ray-casting polygon check (rejects Toronto, AK, HI, Mexico with 422)
  3. Zero-mile shortcut (start == finish ─▶ $0.00, 0 calls) & Plan Cache lookup (24h TTL, checksum-keyed)
  4. CachedRouter ─▶ 1 HeiGIT ORS `driving-hgv` call on route miss (0 calls when switching strategies!)
  5. StationIndex.along: densify to 0.5 mi ─▶ vectorized cKDTree match with Census land-area city radius
  6. FuelStrategy: pick stops & gallons (`cheapest` O(n) greedy, `cheapest-exact` MILP, `fewest-stops`)
  7. Douglas-Peucker output simplification (~100 m), penny-reconciled Decimal totals, cache & return
```

### Architecture Highlights
- **Framework-isolated core:** `apps/core/`, `apps/routing/ports.py`, and `apps/planner/` (except `container.py`) have **zero Django imports** and pass `mypy --strict`.
- **Two-level caching (`CachedRouter` + Plan Cache):** Repeating a query hits the plan cache in ~2–3 ms (`ors=0`). Switching `strategy` or `start_fuel_gallons` on the same trip hits the route cache in ~8–60 ms (`ors=0`).
- **100% offline station geocoding:** 3,676 cities (96.56%) matched 2024 US Census Gazetteer (`places` + `cousubs`, including `ALAND_SQMI`) and 131 unincorporated highway towns matched Nominatim into committed [data/city_coordinates.csv](data/city_coordinates.csv) — **3,807 / 3,807 US cities (6,626 / 6,626 stations)**.

---

## Fuel Strategies & Extensibility

Select per request via `?strategy=...`:

| Strategy | Algorithm | When to Use |
| --- | --- | --- |
| `cheapest` *(default)* | `O(n)` monotonic-stack greedy cheapest-ahead | Provably minimum fuel cost in < 1 ms |
| `cheapest-exact` | Continuous sparse `scipy.optimize.milp` (HiGHS) | Exact reference oracle; supports `?stop_penalty=<USD>` to eliminate tiny savings stops |
| `fewest-stops` | `O(n)` interval covering + forward/backward reachability-window tightened MILP | Minimum possible number of stops at the lowest fuel cost among minimum-stop plans |

**Adding a new strategy** (e.g. `least-detour`) requires one class implementing `FuelStrategy` in `apps/planner/strategies/` and one line in `STRATEGIES` in [registry.py](apps/planner/strategies/registry.py) — the service, API, cache keys, and shared strategy contract tests pick it up automatically.

---

## Key Assumptions & Trade-offs

- **Empty start by default (`start_fuel_gallons=0`):** Anchors the initial fill at the cheapest corridor station within 50 miles so every gallon burned on the trip is priced (short <500 mi trips never unexpectedly show `$0.00`). Pass `start_fuel_gallons=50` for the full-tank reading.
- **Arrival near empty:** Destination is priced at `$0`, so the optimizer never buys unused fuel beyond the trip.
- **Contiguous US only:** Enforced via a simplified lower-48 US polygon ([data/us_contiguous_boundary.json](data/us_contiguous_boundary.json)) so coordinates inside a rectangular box (e.g., Toronto `43.6532,-79.3832`) are rejected with `422 outside-service-area`.
- **City-centroid corridor with land-area radius:** Base 5-mile corridor expanded by `min(sqrt(ALAND_SQMI / pi), 10)` miles for city-placed stations so interstate bypasses around large metros (Phoenix, Dallas, San Antonio) do not drop stations.
- **Invoice reconciliation:** Prices and gallons are displayed to 3 decimals, stop cost is `ROUND_HALF_UP` to cents from those displayed quantities, and `total_fuel_cost` is the exact sum of stop costs.
- **Duplicate OPIS listings:** 487 stations appear multiple times with undated prices; prices are averaged and `price_observations` is recorded.

---

## Measured Performance (Live HeiGIT ORS + All 6,626 Seeded Stations)

| Scenario | HTTP | Wall Time | Stops | Total Cost | ORS Calls | Cache |
| --- | --- | --- | --- | --- | --- | --- |
| `GET /healthz` (cold index build, 6,626 stations) | 200 | 77.5 ms | — | — | 0 | — |
| `Chicago, IL → Dallas, TX` (cold, `cheapest`) | 200 | 1,499 ms *(ORS ~1.4s)* | 4 | `$276.10` | 1 | miss |
| `Chicago, IL → Dallas, TX` (repeat) | 200 | **1.9 ms** | 4 | `$276.10` | 0 | hit |
| `Chicago, IL → Dallas, TX` (`fewest-stops`) | 200 | **36.4 ms** | 2 | `$285.89` | 0 | route hit |
| `Chicago, IL → Dallas, TX` (`stop_penalty=10`) | 200 | **60.7 ms** | 2 | `$285.89` | 0 | route hit |
| `Chicago, IL → Dallas, TX` (`/map` HTML) | 200 | **7.9 ms** | 4 | `$276.10` | 0 | hit |
| `New York, NY → Los Angeles, CA` (cold, `cheapest`) | 200 | 1,542 ms *(ORS ~1.5s)* | 11 | `$831.41` | 1 | miss |
| `New York, NY → Los Angeles, CA` (repeat) | 200 | **3.3 ms** | 11 | `$831.41` | 0 | hit |
| `New York, NY → Los Angeles, CA` (`fewest-stops`) | 200 | **55.9 ms** | 6 | `$838.36` | 0 | route hit |
| `Austin, TX → Dallas, TX` (<500 mi, empty / full) | 200 | 948 ms / **8.0 ms** | 1 / 0 | `$55.25` / `$0.00` | 1 / 0 | miss / route hit |
| `Toronto, ON` or `43.6532,-79.3832` | 422 | **2.9–4.0 ms** | — | — | 0 | — |
| Coast-to-coast KD-tree match (`StationIndex.along`) | — | **1.9 ms** | — | — | — | — |

---

## Testing & Code Quality

The entire test suite runs **100% offline** (using `respx` for HTTP mocking and recorded ORS fixtures) in ~1.5 seconds:

```bash
make check    # ruff check, ruff format --check, mypy apps, pytest (72 tests, 96% coverage)
```

---

## Next Steps (Production Evolution)

- **Highway-exit coordinates:** Match the 58.3% exit-numbered addresses (`I-80, EXIT 73`) offline against OSM `highway=motorway_junction` nodes for pinpoint highway placement (`TruckStop.lat/lng` and `StationRepository` already support independent per-station coordinates).
- **Detour fuel costing:** Factor `off_route_miles` into fuel consumption and range.
- **Self-hosted OSRM / Valhalla:** Swap behind the `Router` protocol when hosted free-tier quotas bind.
- **Shared Redis + Postgres deployment:** Enable `DATABASE_URL` and `REDIS_URL` with multi-worker Gunicorn so `/route-plan` and `/route-plan/map` share cache across workers.
- **Live fuel price ingestion:** Replace static CSV import with a scheduled price feed bumping `data_checksum` automatically.
