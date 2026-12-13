# Fuel Route Optimizer

Django API: given a start and finish location in the USA, returns the route, fuel stops (500-mile range, 10 MPG) and the total fuel cost, with one routing call per uncached request. Stops minimize cost by default; other strategies are selectable per request.

Work in progress. Requirements, assumptions, design and plan live in [docs/](docs/README.md); the API contract is [docs/openapi.yaml](docs/openapi.yaml).

## Quick start

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env   # add a free OpenRouteService key
make install seed run
curl localhost:8000/healthz
```

## Development

```bash
make check      # ruff, mypy, pytest
make docs-zip   # dist/fuel-route-optimizer-docs.zip for sharing the docs
```
