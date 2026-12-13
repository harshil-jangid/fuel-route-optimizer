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

## Signs of AI slop to strip before every PR

- Comments that narrate the next line, banner comments, emoji, docstrings that start "This function".
- One-method wrapper classes that only forward a call.
- Unused settings, files or abstractions; placeholder tests; empty modules created "for later".
- Broad try/except that hides errors; checks for states that cannot happen.
- README or docs claims the code does not back up.

## Test plan

| Layer | What it proves | Tools |
| --- | --- | --- |
| Geometry | Haversine within 0.5% on known city pairs, densify step limit, chord conversion | pytest |
| Strategy contract | Every registered strategy: tank never negative, no leg over range, no overfill, reaches destination, totals add up, infeasible gap raises | pytest, parametrized over `STRATEGIES` |
| Greedy cases | Cheaper station ahead, fill-up, destination in range, equal prices, infeasible gap, empty start, full start, no station near the start | `pytest.mark.parametrize` |
| Greedy vs exact | Same cost as `cheapest-exact` on 200 seeded random small routes | pytest |
| Fewest stops | Never more stops than `cheapest` on the same input | pytest |
| Registry | Unknown name raises `UnknownStrategy` with the valid names | pytest |
| Station index | A station 3 miles off the route matches with the right mile marker; one 8 miles off does not; the per-city cut keeps the cheapest | pytest, synthetic route |
| Importer | Canadian rows dropped, repeated stations averaged, second run changes nothing, whitespace trimmed | pytest-django |
| ORS adapter | Recorded response maps to a `Route` in miles; preference is sent; timeout and 429 map to `RoutingUnavailable` | respx |
| API | Response matches the OpenAPI schema; router called once on a miss, zero times on a hit; strategy changes the cache key; each 400 and 422 case | DRF test client, fake router |

Targets: 85% coverage on `planner` and `stations`; `make test` under 10 seconds with no network.

## Git workflow

The repository history is part of the submission, so it follows a team workflow.

**Branches**

- `main` is always green and deployable. Nothing is committed to it directly after the initial setup.
- One branch per phase, named by type: `feature/…`, `docs/…`, `chore/…`, `fix/…`.

**Each phase**

1. `git switch main && git pull`
2. `git switch -c feature/<name>`
3. Small commits, each passing `make check`, with imperative subjects: "Add greedy fuel strategy", not "added stuff".
4. Push and open a pull request using the template: what, why, how tested, notes for the reviewer.
5. CI runs `make check` on the PR; it must pass.
6. Self-review the diff for slop (list above), then merge with **Create a merge commit**, so the individual commits stay visible, and delete the branch.
7. Pull `main` and start the next branch.

**Identity**

- Commits use the personal identity set in the repository's local Git config, never a work email.
- `gh` commands for this repository run with the personal account's token for that one command (`GH_TOKEN=$(gh auth token -u harshil-jangid) gh pr create …`), so the machine's active account is never switched.
- No AI attribution lines in commits or PRs.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request: set up uv and Python 3.13, `uv sync --locked`, then `make check` (ruff, ruff format check, mypy, pytest).
