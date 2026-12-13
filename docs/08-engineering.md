# 08 · Engineering standards, tests and Git workflow

The code should read like a careful senior engineer wrote it: small typed functions, names that explain themselves, and comments only where the code cannot say why.

## Coding standards

- Python 3.13, Django 6.1.4, DRF 3.18, dependencies locked with uv.
- ruff for lint and format (rule sets E, F, I, B, UP, SIM, N, RUF, DJ), line length 100; mypy strict on `core` and `planner`, with the Django and DRF plugins elsewhere.
- Type hints on every public function; frozen dataclasses for values; no loose dicts across layers.
- Functions short enough to read at a glance, one level of abstraction each.
- Comments only for a reason the code cannot state, such as the chord-distance conversion. No docstrings that repeat a name, no commented-out code, no TODOs.
- `Decimal` for money at every boundary; floats only for geometry and gallons inside strategies.
- Tunables live in settings and are read once in `container.py`; no magic numbers in logic.
- Failures raise typed exceptions; no bare `except`, no `None` returned where an exception carries the reason.
- One structured log line per request: route miles, candidates, strategy, stops, cache hit, took_ms.
- Ask before adding a dependency.

## Pre-merge code review checklist

- Remove redundant comments that narrate the next line, banner comments, and docstrings that only repeat a function name.
- Avoid thin one-method wrapper classes that only forward a call without adding behavior.
- Remove unused settings, dead code, placeholder tests and empty modules created "for later".
- Never catch broad exceptions silently; avoid defensive checks for impossible states.
- Confirm README and docs match actual code behavior and contracts.

## Test plan

| Layer | What it proves | Tools |
| --- | --- | --- |
| Geometry | Haversine within 0.5% on known city pairs, densify step limit, chord conversion, Douglas-Peucker simplification, lower-48 polygon rejects Toronto (`43.6532,-79.3832`) and Tijuana while accepting contiguous US points | pytest |
| Strategy contract | Every registered strategy: tank never negative, no leg over range, no overfill, reaches destination, `round_cents(gallons * price) == cost`, totals add up, zero-mile trip returns `$0.00`, infeasible gap raises with reason | pytest, parametrized over `STRATEGIES` |
| Greedy cases | Cheaper station ahead, fill-up, destination in range, equal prices, infeasible gap, empty start, full start, `start_fuel_gallons > 0` ignores start window, no station near empty start | `pytest.mark.parametrize` |
| Greedy vs exact | `O(n)` greedy matches exact continuous MILP (`cheapest-exact`, `stop_penalty=0`) on 200 seeded random routes | pytest |
| Fewest stops | Never more stops than `cheapest` on the same input; optimal cost among minimum-stop plans | pytest |
| Registry | Unknown name raises `UnknownStrategy` with the valid names | pytest |
| Station index | Base corridor and land-area-expanded city corridor matching, `cos(lat)` bounding-box padding, mile marker scaling, zero-length route guard, duplicate mile-marker deduplication, cheapest-per-coordinate cut | pytest, synthetic route |
| Importer | Canadian rows dropped, repeated stations averaged, second run changes nothing, whitespace trimmed, land area stored | pytest-django |
| ORS adapter & caching | Recorded response maps to a `Route` in miles; `radiuses` and `preference` sent; timeout/502/503 retried once (never 4xx/429); 6,000 km limit maps to 422; `CachedRouter` avoids repeat ORS calls | respx |
| API | Response matches OpenAPI schema (`geojson` `FeatureCollection`, `routing_calls`, `geocoding_calls`); router called once on route miss, zero times on plan hit or strategy switch; `map.html` uses `json_script`; each 400 and 422 case including Toronto coords | DRF test client, fake router |

Targets: 85% coverage on `planner` and `stations`; `make test` under 10 seconds with no network.

## Git workflow

The repository history follows a standard feature-branch workflow.

**Branches**

- `main` is always green and deployable. Nothing is committed to it directly after the initial setup.
- One branch per phase, named by type: `feature/…`, `docs/…`, `chore/…`, `fix/…`.

**Each phase**

1. `git switch main && git pull`
2. `git switch -c feature/<name>`
3. Small, logical commits, each passing `make check`, with imperative subjects: "Add greedy fuel strategy", not "added stuff".
4. Push and open a pull request using the template: what, why, how tested, notes for the reviewer.
5. CI runs `make check` on the PR; it must pass.
6. Self-review the diff against the checklist above, then merge with **Create a merge commit**, so individual commits stay visible, and delete the branch.
7. Pull `main` and start the next branch.

**Identity**

- Commits use the repository's configured local Git identity.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request: set up uv and Python 3.13, `uv sync --locked`, then `make check` (ruff, ruff format check, mypy, pytest).
