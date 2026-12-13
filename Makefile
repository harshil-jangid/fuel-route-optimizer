.PHONY: install run seed test lint format check docs-zip

install:
	uv sync

run:
	uv run $(if $(wildcard .env),--env-file .env,) python manage.py runserver

seed:
	uv run python manage.py migrate
	uv run python manage.py import_fuel_prices

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy apps

format:
	uv run ruff check --fix .
	uv run ruff format .

check: lint test

docs-zip:
	mkdir -p dist
	rm -f dist/fuel-route-optimizer-docs.zip
	zip -qr dist/fuel-route-optimizer-docs.zip docs
	@echo dist/fuel-route-optimizer-docs.zip
