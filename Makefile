.PHONY: help up down build logs shell migrate makemigrations seed reset test cov lint format lock

help:  ## Show this help
	@grep -E '^[a-z_-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

up:  ## Start everything (app on :8000, Mailpit on :8025)
	docker compose up --build

down:  ## Stop everything (keeps the database)
	docker compose down

build:  ## Rebuild images
	docker compose build

logs:  ## Follow logs
	docker compose logs -f

shell:  ## Open a shell inside the web container
	docker compose run --rm web bash

migrate:  ## Apply migrations
	docker compose run --rm web python manage.py migrate

makemigrations:  ## Create migrations (tell the team first, see CONTRIBUTING.md)
	docker compose run --rm web python manage.py makemigrations

seed:  ## Rebuild the demo company (Kestrel Supply Co.) with seed 42
	docker compose run --rm web python manage.py seed_demo --seed 42

reset:  ## Wipe ALL local data (database + model cache) and start fresh, then seed
	docker compose down -v
	docker compose up -d --build
	docker compose run --rm web python manage.py seed_demo --seed 42

test:  ## Run the tests
	docker compose run --rm web pytest

cov:  ## Run tests with coverage and check >=70% per app
	docker compose run --rm web sh -c "pytest --cov --cov-report=json --cov-report=term && python scripts/check_coverage_per_app.py coverage.json --min 70"

lint:  ## Check lint and formatting
	docker compose run --rm web sh -c "ruff check . && ruff format --check ."

format:  ## Auto-fix lint problems and format the code
	docker compose run --rm web sh -c "ruff check --fix . && ruff format ."

lock:  ## Re-pin dependencies after editing requirements*.in (runs inside Docker)
	docker compose run --rm --no-deps web sh -c "uv pip compile requirements.in --python-version 3.12 --universal -o requirements.txt && uv pip compile requirements-dev.in --python-version 3.12 --universal -o requirements-dev.txt"
