# VisitorPass

Multi-tenant visitor register for factories and offices, operated by the guard at the gate.
The design is in `docs/design.md`; the project rules are in `CLAUDE.md`.

## You need

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself)
- Node.js 22.12 or newer, with npm
- Docker with Compose, running
- GNU Make

## From a fresh clone

```sh
make setup    # install everything; creates .env from .env.example if missing
make dev      # start PostgreSQL, backend and frontend; Ctrl+C stops backend and frontend
```

- Frontend: http://localhost:5173 (`/guard` and `/admin`)
- Backend health check: http://localhost:8000/healthz
- API docs: http://localhost:8000/docs

PostgreSQL keeps running after Ctrl+C. Stop it with `docker compose down`; the data is kept.
If port 5432 is taken, change `POSTGRES_PORT` and the port in `DATABASE_URL` and
`MIGRATION_DATABASE_URL` in `.env`.

## Other commands

```sh
make test                         # backend tests
make lint                         # ruff, mypy and eslint
make migrate                      # apply database migrations (starts PostgreSQL if needed)
make db-reset                     # delete the local database and its data, recreate the roles, migrate
cd frontend && npm run build      # production build, written to frontend/dist
```

`.env` is for local use only and is ignored by git. Never commit real secrets.
