# Fuel Route Optimizer

Django API: given a start and finish location in the USA, returns the route, cost-optimal fuel stops (500-mile range, 10 MPG) and the total fuel cost, with one routing call per uncached request.

Work in progress. The design, assumptions and API contract are in [docs/design.md](docs/design.md) and [docs/openapi.yaml](docs/openapi.yaml).

## Quick start

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env   # add a free OpenRouteService key
make install seed run
curl localhost:8000/healthz
```

## Development

```bash
make check   # ruff, mypy, pytest
```
