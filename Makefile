.PHONY: setup dev test test-frontend lint migrate db-reset \
	setup-backend setup-frontend db dev-backend dev-frontend lint-backend lint-frontend

setup: .env setup-backend setup-frontend

# Created once from the example; an existing .env is never overwritten.
.env:
	cp .env.example .env

setup-backend:
	cd backend && uv sync --locked

setup-frontend:
	cd frontend && npm ci

db: .env
	docker compose up -d --wait db

# Starts the database, then runs backend and frontend together. Ctrl+C stops both.
dev: db
	$(MAKE) -j2 dev-backend dev-frontend

dev-backend:
	cd backend && uv run --locked --env-file ../.env uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

# Tests need PostgreSQL: conftest creates and migrates its own database, visitorpass_test.
test: db
	cd backend && uv run --locked --env-file ../.env pytest

test-frontend:
	cd frontend && npm test

lint: lint-backend lint-frontend

lint-backend:
	cd backend && uv run --locked ruff check .
	cd backend && uv run --locked ruff format --check .
	cd backend && uv run --locked mypy

lint-frontend:
	cd frontend && npm run lint

migrate: db
	cd backend && uv run --locked --env-file ../.env alembic upgrade head

# Deletes the local database volume and all its data, recreates it (which runs
# docker/db-init) and applies migrations. Use after changing role passwords in .env.
db-reset: .env
	docker compose down -v
	$(MAKE) migrate
