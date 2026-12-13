# Fuel route optimizer

`docs/` is the single source of truth. Read docs/README.md first, then the documents
relevant to the change, and docs/openapi.yaml for anything touching the API. When a
decision changes, update the docs in the same pull request.

## Rules
- Python 3.13, Django 6.1, DRF 3.18. Manage dependencies with uv.
- core/, routing/ports.py and planner/ never import Django.
- Services depend on the protocols in routing/ports.py and planner/strategies/base.py.
  Wire concrete classes only in planner/container.py.
- New fuel strategies: one class plus one line in planner/strategies/registry.py; they must
  pass the shared strategy contract tests.
- Money is Decimal: 2 places for cost, 3 for price and gallons, ROUND_HALF_UP.
- No comments that restate code, no docstrings on private functions,
  no commented-out code, no TODOs, no empty modules created for later.
- Short functions, full type hints, frozen dataclasses for values.
- Every change ships with tests. The suite runs offline (respx for HTTP).
- Run `make check` before calling a task done.
- Ask before adding a dependency that is not in pyproject.toml.

## Git
- One branch per phase (docs/09-delivery-plan.md), PR into main, merge commit.
- Personal identity only; run gh with GH_TOKEN="$(gh auth token -u harshil-jangid)".
- No AI attribution in commits or PRs.
