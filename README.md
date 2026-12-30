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
as a guard made on the admin screens or with the commands below.

While working on the frontend, `cd frontend && npx vitest` reruns the tests on every change.

## Theme

Every colour is a CSS variable in `frontend/src/theme/tokens.css`, with the radius, spacing and font stacks.
Use them as `var(--card)`; `styles.css` and the components hold no colours of their own. Only the QR code
does: it stays black on white.

To add a colour, give it a name for its job and put it in three places in that file: the light value under
`:root`, and the same dark value in both dark blocks. For a text colour, also add the pair of text and
background to the contrast test in `frontend/src/theme/theme.test.jsx`. If you change `--page`, change it in
`frontend/index.html` and `frontend/src/theme/theme.js` too. `make test-frontend` fails if
these copies differ or a listed pair is hard to read.

In `frontend/src/styles.css`, a rule that changes a shared part only for the guard screens starts with
`.guard`, so the admin and host pages stay as they are (`docs/decisions/0021-guard-screens-look.md`).

The dropdown offers System, Light and Dark. The browser stores only `light` or `dark`; System removes the
value. The reasons are in `docs/decisions/0020-design-tokens-and-theme.md`.

## Setting up a client

These commands run as the schema owner (`MIGRATION_DATABASE_URL`) and write audit events. A
temporary PIN, password or backup code is printed once and never stored in clear. Run them in `backend/`:

```sh
alias vp='uv run --locked --env-file ../.env python -m app.cli'

vp create-tenant --code acme --name "Acme Forgings"          # code: 3 to 20 of a-z, 0-9, hyphen
vp create-site --tenant acme --name "Pune plant"             # prints the site ID
vp create-gate --tenant acme --site SITE_ID --name "Main gate"
vp create-user --tenant acme --role guard --code g1 --name "Ravi" --site SITE_ID --mobile 9876543210
vp create-user --tenant acme --role admin --code boss --name "Asha"   # prints a temporary password
vp reset-pin --tenant acme --user g1                         # new temporary PIN, clears a lockout
vp issue-backup-code --tenant acme --user g1                 # stands in for the OTP once, for 1 hour
vp list-admins --tenant acme                                 # state of each admin, never a secret
vp reset-admin-password --tenant acme --user boss            # new temporary password, clears a lock
vp reset-admin-totp --tenant acme --user boss                # lost phone: authenticator off, new password
vp set-admin-active --tenant acme --user boss --active false # also signs the admin out
vp set-setting --tenant acme --name otp_at_check_in --value true
vp set-setting --tenant acme --name allowed_country_codes --value +91,+971
vp set-setting --tenant acme --name approval_expiry_minutes --value 45
vp set-setting --tenant acme --name guard_session_hours --value 8
vp create-host --tenant acme --name "Asha Rao" --mobile 9812345678 --department Stores
vp list-hosts --tenant acme                                  # host IDs, and the last 4 digits of each mobile
vp update-host --tenant acme --host HOST_ID --active false
```

`set-setting` changes one of `otp_at_check_in`, `otp_at_check_out` (both `false` by default),
`allowed_country_codes` (default `+91`; the first is used for a number typed without a code),
`approval_expiry_minutes` (how long a host has to answer: default 30, from 5 to 1440) and
`guard_session_hours` (how long a guard stays signed in: default 6, from 1 to 12). A change is
written to the audit trail and applies at once to every visit, except that an approval link already
sent keeps its time and a guard already signed in keeps the end of the session. Admins can change the
same settings on a screen, see "Admin settings" below.

A host is at every site unless `create-host` gets `--site SITE_ID`. `create-host` also takes
`--email`. `update-host` changes `--name`, `--mobile`, `--email`, `--department`, `--active` and
`--site` (or `--all-sites`). Disabling a host or changing the mobile stops the links already sent.
The admin screens now also manage hosts, see "Admin hosts" below. Unlike them, `vp` does not check
whether the site is active or whether another host has the same mobile.

Guards can be added on the admin screens instead, see "Admin guards and devices" below. `create-user`,
`reset-pin` and `issue-backup-code` still work. Sites, gates and admins are made and changed only with
`vp`.

Uploaded photos are kept in `backend/var/photos`, which git ignores; change it with `PHOTO_DIR`.

## Admin sign-in

After pulling this slice, add `ADMIN_AUTH_KEY` to `.env` (at least 32 characters, for example from
`openssl rand -hex 32`) and run `make migrate` once: it applies migration 0006. An admin made before
that has no password; give one with `vp reset-admin-password`.

1. Open http://localhost:5173/admin and enter the company code, login and temporary password. It
   works for 72 hours.
2. Choose a password of at least 12 characters.
3. Scan the QR code with an authenticator app, or type the setup key, and enter the app's code.
4. Save the 10 recovery codes and press "I saved them". Only then is the authenticator on.

After that, sign-in takes the password and a code from the app, or a recovery code. A session ends
after 30 minutes without use, after 8 hours, or when the tab is closed. Keep `ADMIN_AUTH_KEY`: if it
changes, every admin needs `vp reset-admin-totp`. The reasons are in
`docs/decisions/0013-admin-sign-in.md`.

## Admin visitor register

After pulling this slice, run `make migrate` once: it applies migration 0007, which adds indexes only.

Under Visits, an admin sees the visits of the last 7 days, with filters, a search by name, company
or mobile, and a CSV export of at most 92 days and 50,000 rows. Opening a visit shows the full mobile.
Opening a visit, looking at a photo and exporting are written to the audit trail.

`DISPLAY_UTC_OFFSET_MINUTES` in `.env` is optional: the minutes ahead of UTC for the days and times on
the admin screens and in the CSV (default 330, India). Stored times stay in UTC.

The endpoints are under `/api/v1/admin` (see the API docs). The reasons are in
`docs/decisions/0014-admin-visitor-register.md`.

## Admin hosts

After pulling this slice, run `make migrate` once: it applies migration 0008, which lets the API add and
change hosts, but not delete them. Without it, the list works and saving fails.

Under Hosts, an admin lists and searches the client's hosts, adds one, changes the details, replaces the
mobile number, and switches a host off or on. The screens show only the last 4 digits of a mobile. If
another host already has the number, the screen asks before saving. Every change is written to the audit
trail, without names, mobiles or emails.

Endpoints, under `/api/v1` (details in the API docs):

- `POST /admin/hosts/search`: the list; the search text is in the body
- `GET /admin/hosts/{id}`: one host
- `POST /admin/hosts`: add a host
- `PATCH /admin/hosts/{id}`: change a host, or switch it off or on

The reasons are in `docs/decisions/0016-admin-hosts.md`.

## Admin guards and devices

After pulling this slice, run `make migrate` once: it applies migration 0009, which lets the API add and
change guards, but never admins. Without it, the lists work, but adding or changing a guard fails.

To add a guard, open Guards, then "Add guard", and enter a user code, name, mobile and site. The guard's
page then shows a temporary PIN. Hand it over at once: it is shown only once and is gone when you leave
the page. The guard signs in with it and an OTP, and must choose a new PIN. If the PIN is lost, "Reset PIN"
gives another.

On the guard's page an admin also changes the details or the site, replaces the mobile number, makes a
backup code, and switches the guard off or on. Switching off or moving a guard signs them out and ends
their open shift at once. The Devices tab lists the phones guards signed in on; "Block phone" blocks one for
every guard, and there is no undo. Every change is written to the audit trail, without names or mobiles.

Endpoints, under `/api/v1` (details in the API docs):

- `POST /admin/users/search`: the guards; the search text is in the body
- `GET /admin/users/{id}`: one guard
- `POST /admin/users`: add a guard; the reply holds the temporary PIN
- `PATCH /admin/users/{id}`: change the name, mobile or site
- `POST /admin/users/{id}/disable` and `/enable`: switch a guard off or on
- `POST /admin/users/{id}/reset-pin` and `/backup-code`: a new temporary PIN, or a backup code
- `GET /admin/devices`: the phones; filters for guard, site and blocked or not
- `POST /admin/devices/{id}/revoke`: block a phone

The reasons are in `docs/decisions/0017-admin-guards-and-devices.md`.

## Admin settings

After pulling this slice, run `make migrate` once: it applies migration 0010, which lets the API change a
client's settings and nothing else of the client. Without it, the screen opens, but saving fails.

`SESSION_HOURS` is gone from `.env`. A value left there is ignored: every client has 6 hours until its
setting `guard_session_hours` is changed.

Under Settings, an admin changes the OTP at check-in and check-out, the allowed country codes, the time for
the host's answer and the guard session length. They apply to all sites. The screen shows the default and
the limits of each, and asks before a risky change. A new session length applies from each guard's next
sign-in. The time offset is shown only; `DISPLAY_UTC_OFFSET_MINUTES` sets it for every client.

`vp set-setting` still works, with the same checks. It overwrites whatever is there.

Endpoints, under `/api/v1` (details in the API docs):

- `GET /admin/settings`: the settings with their defaults and limits
- `PATCH /admin/settings`: change one or more, each with the value the admin saw

The reasons are in `docs/decisions/0018-admin-settings.md`.

## Admin force-out

This slice needs no migration.

If a visitor left without checking out, an admin can close the visit: open it under Visits, then "Force out",
and give a reason and a note. It works for every site of the client, also one that is switched off. There is
no undo, and the visitor is no longer on the guards' list, so check first that they have really left. The
register marks these visits "by admin", and its CSV has a new last column, "Closed by admin". Anything that
reads the CSV by position must be checked. Each force-out is written to the audit trail, without the note,
names or mobiles.

Endpoint, under `/api/v1` (details in the API docs):

- `POST /admin/visits/{id}/force-out`: close an open visit; needs an `Idempotency-Key` header

The reasons are in `docs/decisions/0019-admin-force-out.md`.

## Admin dashboard, reports and audit trail

After signing in, an admin starts on the dashboard: today's numbers and the check-ins of each hour. The
menu also leads to Reports (host approvals and OTP overrides) and Audit (search and CSV export of the
audit trail), each over at most 92 days. These screens need migration 0007, like the register.

"Verify chain" on the audit screen checks that no event was changed or removed. It goes through the trail
5,000 events at a time, with pauses, so a long trail takes many minutes. It cannot notice that the newest
events were removed before it started. The reasons are in
`docs/decisions/0015-admin-dashboard-reports-audit.md`.

## SMS and host approval

After pulling the host approval slice, run `make migrate` once: it applies migration 0005.

With `SMS_BACKEND=console` nothing is sent. The backend's terminal shows each message in full, with
the mobile number and the OTP or the host's working link. The backend refuses to start with it
unless `APP_ENV=local`. Open that link in a browser to answer as the host: the page at `/a/` needs
no sign-in and reads the token after the #.

These are environment variables; `.env.example` shows them with fake values. The backend does not
start if a chosen provider lacks one of its values.

- `SMS_BACKEND`: the primary provider: `console` (default), `msg91` or `fast2sms`
- `SMS_FALLBACK_BACKEND`: the other real provider, tried when the primary fails; optional
- `SMS_TEXT_OTP_ENTRY`: the approved OTP text, with `{code}`
- `SMS_TEXT_APPROVAL_REQUEST`: the approved host text, with `{site}` and `{link}` in the same order
- `MSG91_AUTH_KEY`: the MSG91 key
- `MSG91_SENDER_ID`: the sender ID; optional, sent only if set
- `MSG91_TEMPLATE_OTP_ENTRY`: the template ID of the OTP message
- `MSG91_TEMPLATE_APPROVAL_REQUEST`: the template ID of the host message
- `FAST2SMS_API_KEY`: the Fast2SMS key
- `FAST2SMS_SENDER_ID`: the sender ID
- `FAST2SMS_MESSAGE_OTP_ENTRY`: the message ID of the OTP message
- `FAST2SMS_MESSAGE_APPROVAL_REQUEST`: the message ID of the host message
- `APPROVAL_LINK_BASE_URL`: the page a host opens (default `http://localhost:5173/a`); must start
  with `https://` unless `APP_ENV=local`
- `APPROVAL_RESEND_AFTER_SECONDS`: the wait between two links for one visit (default 60)
- `APPROVAL_LINKS_PER_VISIT`: the most links for one visit (default 5)
- `APPROVAL_LINKS_PER_HOST_PER_HOUR`: the most links to one host in an hour (default 30)

Endpoints, under `/api/v1` (details in the API docs at http://localhost:8000/docs):

- `POST /hosts/search` (guard): the active hosts of the guard's site, by name
- `POST /visits` (guard): with a `host_id` it now also sends the host a link
- `GET /visits/approvals` (guard): requests for visitors still inside, `pending` by default
- `GET /visits/{id}/approval` (guard): the approval state of one visit
- `POST /visits/{id}/resend-link` (guard): a new link; the old one stops working
- `POST /approval-link/view` (host, no login): what the request is about; the token is in the body
- `POST /approval-link/decide` (host, no login): approve, approve from a time, or reject

The reasons are in `docs/decisions/0012-host-approval-link-and-sms-providers.md`.

## Older .env files

An `.env` made before guard sign-in needs `JWT_SECRET` and `OTP_HMAC_KEY`, and one made before admin
sign-in needs `ADMIN_AUTH_KEY` (see `.env.example`). The backend does not start without them.

`.env` is for local use only and is ignored by git. Never commit real secrets.
