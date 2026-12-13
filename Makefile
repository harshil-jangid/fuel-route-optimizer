.PHONY: install run seed test lint format check

install:
	uv sync

run:
	uv run $(if $(wildcard .env),--env-file .env,) python manage.py runserver

seed:
	uv run python manage.py migrate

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
