# 09 · Delivery plan

Phases, branches, milestones and verification checklist. Update the status column as each phase merges.

## Phases

| Phase | Branch | Scope | Done when | Status |
| --- | --- | --- | --- | --- |
| 0 | `main` (initial setup) | Repo, design pack, OpenAPI draft, Django scaffold | `make check` passes | Done |
| 1 | `docs/requirements-and-ci` | Handoff docs in `docs/`, strategy design, CI workflow, PR template | First PR merged with CI green | Done |
| 1b | `docs/design-review-fixes` | Lower-48 polygon check, exact MILP solver, `CachedRouter`, land-area city corridor, OpenAPI/doc reconciliation | Review fixes merged with CI green | Done |
| 2 | `feature/station-data` | Live ORS check (NYC→LA, Miami→Seattle, `recommended`/`fastest`/`shortest`, `radiuses`), Census gazetteer + ZCTA + lower-48 polygon, City (`land_area_sqmi`) and TruckStop models, `import_fuel_prices`, `geocode_cities` (with optional offline OSM exit lookup), committed `city_coordinates.csv`, `make seed` wired, importer tests | `make seed` loads ~6,600 stations offline; coverage numbers recorded in [02-data.md](02-data.md) | Planned |
| 3 | `feature/station-index` | `core/geo.py` (haversine, densify, Douglas-Peucker, lower-48 polygon), `core/money.py`, `StationIndex` with KD-tree effective corridor, `cos(lat)` bbox padding, mile-marker dedup, checksum, tests | Synthetic-route tests pass; match under 40 ms on coast-to-coast route | Planned |
| 4 | `feature/fuel-strategies` | Domain types, `FuelProblem`, registry, `O(n)` `cheapest`, `scipy.optimize.milp` `cheapest-exact` and `fewest-stops`, zero-mile handling, contract tests, greedy-vs-exact property test | All strategy tests pass; MILP under 50 ms on coast-to-coast route | Planned |
| 5 | `feature/routing-providers` | Ports, `OrsRouter` (`radiuses`, preference, 6,000 km handling), `CachedRouter`, `GazetteerGeocoder` (cities + ZIP), `CachedGeocoder(OrsGeocoder)`, `ChainGeocoder` with polygon guard, recorded-fixture tests | Chicago→Dallas fixture maps to `Route`; failure cases and cache hits verified | Planned |
| 6 | `feature/route-plan-api` | Service, thread-safe lazy container, two-level cache, view, serializers (`geojson` `FeatureCollection`, split `routing_calls`/`geocoding_calls`), RFC 9457 errors, full `/healthz`, API tests | Acceptance criteria in [03-prd.md](03-prd.md) pass (except map page) | Planned |
| 7 | `feature/map-page` | Leaflet page using `json_script` and the plan's `FeatureCollection` | `map_url` renders in browser with zero extra routing calls | Planned |
| 8 | `docs/delivery` | Final README with measured timings, Postman collection in `docs/`, optional `docker-compose.yml` + `prod` Postgres/Redis drivers, fresh-clone test | Fresh clone to running API in under 5 minutes | Planned |

Phases 3, 4 and 5 do not depend on each other and can be executed in any order once Phase 2 confirms data coverage and ORS behavior.

## Early verification items

- [ ] Free OpenRouteService key configured in `.env`
- [ ] First live ORS call: New York → Los Angeles and Miami → Seattle on `driving-hgv` (`recommended`, `fastest`, `shortest`, `radiuses: [2000, 2000]`) to confirm latency, distance limit and preference support
- [ ] US Census Gazetteer places file (including `ALAND_SQMI`), optional ZCTA file and simplified lower-48 boundary polygon added to `data/`

## README outline

1. One paragraph on what the API does and the one-routing-call guarantee.
2. Quick start: free ORS key, `cp .env.example .env`, `make install seed run`, one curl example; optional docker-compose.
3. Example request and trimmed response.
4. Architecture overview with request-flow diagram.
5. Fuel strategies (`cheapest`, `cheapest-exact`, `fewest-stops`), route preferences, and how to register a new strategy.
6. Assumptions and trade-offs from [01-requirements.md](01-requirements.md).
7. Measured cold, route-cached, and plan-cached timings.
8. Running tests, linters and type checks.
9. Future improvements: full OSM exit geocoding, detour fuel costing, self-hosted OSRM/Valhalla, live price ingestion.

## Release verification checklist

- [ ] Fresh clone to running API via README quick start verified in under 5 minutes
- [ ] `.env.example` up to date and no secrets committed
- [ ] Postman collection present in `docs/`
- [ ] All feature PRs merged with `main` green in CI
- [ ] OpenAPI schema matches live responses and error payloads
