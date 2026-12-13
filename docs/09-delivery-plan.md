# 09 · Delivery plan

Phases, branches, timing, the Loom script and the submission checklist. Update the status column as each phase merges.

**Deadline**: submit by 10 PM IST Monday, Dec 14, 2026, ahead of the cutoff at about 2:25 AM IST Tuesday, Dec 15.

## Phases

| Phase | Branch | Scope | Done when | When | Status |
| --- | --- | --- | --- | --- | --- |
| 0 | `main` (initial setup) | Repo, design pack, OpenAPI draft, Django scaffold | `make check` passes | Sun | Done |
| 1 | `docs/requirements-and-ci` | Handoff docs in `docs/`, strategy design, CI workflow, PR template, `make docs-zip` | First PR merged with CI green | Sun | In progress |
| 2 | `feature/station-data` | Coverage spike (gazetteer match rate, corridor hits on 3 to 4 routes, corridor width decided), City and TruckStop models, `import_fuel_prices`, `geocode_cities`, committed `city_coordinates.csv`, importer tests | `make seed` loads about 6,600 stations offline; coverage numbers recorded in [02-data.md](02-data.md) | Sun | |
| 3 | `feature/station-index` | `core/geo.py`, `StationIndex` with KD-tree corridor match, mile markers, per-city cut, checksum, tests | Synthetic-route tests pass; match under 40 ms on a coast-to-coast route | Sun | |
| 4 | `feature/fuel-strategies` | Domain types, `FuelProblem`, registry, `cheapest`, `cheapest-exact`, `fewest-stops`, contract tests, greedy-vs-exact property test, timing of the exact solver | All strategy tests pass; exact solver timing recorded | Mon AM | |
| 5 | `feature/routing-providers` | Ports, `OrsRouter` with route preference, `GazetteerGeocoder`, `OrsGeocoder`, `ChainGeocoder`, recorded-fixture tests | Chicago to Dallas fixture maps to a `Route`; failure cases map to typed errors | Mon AM | |
| 6 | `feature/route-plan-api` | Service, container, cache, view, serializers, problem+json errors, full `/healthz`, API tests | Acceptance criteria in [03-prd.md](03-prd.md) pass, except the map | Mon | |
| 7 | `feature/map-page` | Leaflet page with route line and stop markers | `map_url` renders in a browser with no extra routing call | Mon | |
| 8 | `docs/delivery` | Final README with measured timings, Postman collection in `docs/`, optional docker-compose, cleanup | Fresh clone to running API in under 5 minutes | Mon PM | |
| | none | Record the Loom, make the repo public or add the reviewer, submit | Links sent through Spotter's form | Mon PM | |

Phases 3, 4 and 5 do not depend on each other; reorder them if Phase 2 turns up a surprise.

## Blockers to clear early

- [ ] Free OpenRouteService key in `.env` (sign-up is the candidate's own)
- [ ] First live call: New York to Los Angeles on `driving-hgv` with the free key, to confirm route length and daily quota limits
- [ ] Census Gazetteer places file downloaded into `data/` (size confirmed before download)

## README outline

1. One paragraph on what it does and the one-call rule.
2. Quick start: free ORS key, `cp .env.example .env`, `make install seed run`, one curl line; docker-compose as an option.
3. Example request and a trimmed response.
4. How it works, with the architecture diagram.
5. Strategies and route preference, and how to add a strategy.
6. Assumptions and trade-offs, from [01-requirements.md](01-requirements.md).
7. Measured cold and cached timings.
8. Running tests and linters.
9. Next steps: exit coordinates, detour costing, self-hosted OSRM, live prices, separate route cache.

## Loom script (5 minutes)

| Time | Show | Say |
| --- | --- | --- |
| 0:00 to 0:30 | README top | The problem and the one routing call per request |
| 0:30 to 1:30 | Postman: Chicago to Dallas, then New York to Los Angeles | Stops, gallons and total; `meta` shows 1 routing call and the timing |
| 1:30 to 1:50 | The same request again | `X-Cache: HIT`, milliseconds, zero calls |
| 1:50 to 2:20 | Same trip with `strategy=fewest-stops` | Strategies swap per request; fewer stops, slightly higher cost |
| 2:20 to 2:45 | `map_url` in a browser | Route line and stop markers |
| 2:45 to 4:15 | `service.py`, `strategies/`, `index.py` | The flow, the registry, the greedy rule and why it is optimal, the KD-tree corridor |
| 4:15 to 4:45 | `models.py` and the importer | Normalized cities, denormalized coordinates, averaged duplicate prices |
| 4:45 to 5:00 | Test run | Green suite and what comes next |

Rehearse once, open every window first, record in one take.

## Submission checklist

- [ ] README quick start tested from a fresh clone
- [ ] `.env.example` present and no key committed
- [ ] Postman collection in `docs/`
- [ ] All phase PRs merged; `main` green in CI
- [ ] Repository public, or Spotter's reviewer added
- [ ] Loom under 5 minutes, viewable by anyone with the link
- [ ] GitHub and Loom links entered in the form linked from Spotter's mail before 10 PM IST Monday
