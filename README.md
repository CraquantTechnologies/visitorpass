# VisitorPass

Multi-tenant visitor register for factories and offices, operated by the guard at the gate.
The design is in `docs/design.md`; the project rules are in `CLAUDE.md`.

## You need

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself)
- Node.js 22.22.2 or newer (or 24.15 or newer), with npm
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
make test-frontend                # frontend tests (no backend or database needed)
make lint                         # ruff, mypy and eslint
make migrate                      # apply database migrations (starts PostgreSQL if needed)
make db-reset                     # delete the local database and its data, recreate the roles, migrate
cd frontend && npm run build      # production build, written to frontend/dist
```

## Frontend against the local backend

`make dev` runs both. To use two terminals instead, run `make db dev-backend` in one and
`make dev-frontend` in the other. Vite passes `/api` on to the backend at `127.0.0.1:8000`, so
the browser sees one origin and CORS is not needed. Open http://localhost:5173/guard and sign in
as a guard made with the commands below.

While working on the frontend, `cd frontend && npx vitest` reruns the tests on every change.

## Setting up a client

These commands run as the schema owner (`MIGRATION_DATABASE_URL`) and write audit events. A
temporary PIN or backup code is printed once and never stored in clear. Run them in `backend/`:

```sh
alias vp='uv run --locked --env-file ../.env python -m app.cli'

vp create-tenant --code acme --name "Acme Forgings"          # code: 3 to 20 of a-z, 0-9, hyphen
vp create-site --tenant acme --name "Pune plant"             # prints the site ID
vp create-gate --tenant acme --site SITE_ID --name "Main gate"
vp create-user --tenant acme --role guard --code g1 --name "Ravi" --site SITE_ID --mobile 9876543210
vp create-user --tenant acme --role admin --code boss --name "Asha"
vp reset-pin --tenant acme --user g1                         # new temporary PIN, clears a lockout
vp issue-backup-code --tenant acme --user g1                 # stands in for the OTP once, for 1 hour
vp set-setting --tenant acme --name otp_at_check_in --value true
vp set-setting --tenant acme --name allowed_country_codes --value +91,+971
```

`set-setting` changes one of `otp_at_check_in`, `otp_at_check_out` (both `false` by default) and
`allowed_country_codes` (default `+91`; the first is used for a number typed without a code). A
change applies at once to every visit and is written to the audit trail.

With `SMS_BACKEND=console` the OTP is printed in the backend's terminal. Uploaded photos are kept in
`backend/var/photos`, which git ignores; change it with `PHOTO_DIR`.

An `.env` made before guard sign-in needs `JWT_SECRET` and `OTP_HMAC_KEY` (see `.env.example`).
The backend does not start without them.

`.env` is for local use only and is ignored by git. Never commit real secrets.
