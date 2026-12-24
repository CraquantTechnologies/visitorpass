# VisitorPass

Multi-tenant visitor register for factories and offices, operated by the guard at the gate. A Craquant Technologies product.
Phase 1 scope was frozen on 21 December 2026. Do not add features outside it.

Source of truth: `docs/design.md` (design) and `docs/decisions/` (one short file per decision). Read the relevant ones before changing an area. If a request conflicts with them, stop and say so instead of working around it.

## Stack
- Backend: Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic, PostgreSQL (row-level security).
- Frontend: React 18, Vite, PWA. English and Hindi (modern Hinglish) text files.
- Hosting later: Azure India region (Container Apps, Static Web Apps, Blob, Key Vault).
- SMS: provider interface; MSG91 primary, Fast2SMS backup. Never call a provider directly from a route.

## Non-negotiable rules
1. Every table has `tenant_id`. Every request runs with the tenant context set per transaction (`SET LOCAL`), and row-level security is on. Never bypass it.
   All tenant data access goes through `app.db.tenant_session` (decision 0006).
   Never call `session.commit()` inside `tenant_session`; it ends the transaction and the tenant setting with it.
2. The audit trail is append-only with a per-tenant SHA-256 hash chain. No personal data in audit payloads. Never update or delete audit rows.
3. Every gate action (check-in, check-out, approve, force-out) takes an `Idempotency-Key`. Status changes are conditional updates. Only `checked_in` counts as on site.
4. Photos are uploaded first (`POST /photos`) and referenced by a token.
   Upload through `app/providers/photos.py`; the local-disk store is for `APP_ENV=local` only.
5. Each visit stores its own snapshot of name and company. Never rewrite history from the profile.
6. OTP is a client setting at check-in and at check-out (default off). Policy changes apply immediately to every visit. Override needs a reason code, a note and a photo.
   Read client settings with `load_settings` inside the action's transaction. Never cache them (decision 0009).
7. Never log PINs, OTPs, backup codes, tokens, mobile numbers or photo contents. Never put a mobile in a URL: access logs print it.
8. No secrets in git. Config comes from environment variables; `.env.example` holds fake values only.
9. Every feature ships with tests. Tests run against a real PostgreSQL, not a mock.
10. Mobile numbers go through `app/mobile.py`; no other code may assume a country code.

## Frontend rules
- No hard-coded user-visible text in components. Every text is in `src/i18n/en.js` and `src/i18n/hi.js`, with the same keys. A new backend error code needs a message in both.
- Never put tokens, PINs, OTPs or backup codes in the console, a URL or an error message.
- One token refresh at a time (decision 0008). Signed-in calls go through `sendSignedIn` in `src/api/session.js`; never call `/auth/refresh` from anywhere else.

## Commands
- `make setup`: install everything. `make dev`: run database, backend and frontend.
- `make test`, `make test-frontend`, `make lint`, `make migrate`.
- `python -m app.cli set-setting`: change a client setting (see README). Every change is audited.
Use these instead of ad hoc commands.

## Working agreement
- Never run `git commit`, `git push` or change git config. Leave changes uncommitted for the owner to review.
- Branches: start work from dev on a branch named for the slice or fix; open pull requests into dev; never commit or push directly to dev, qa or main; never merge between environments unless asked.
- Work on one slice at a time, from an approved design note. Ask before adding a dependency.
- Keep changes small and explain what you changed and what you tested.
- If something in the design is unclear, ask. Do not guess on security, tenant isolation or audit behaviour.
