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
