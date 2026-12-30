# VisitorPass Phase 1: development design

Dec 16, 2026 @Ashish

## Scope and goals

Phase 1 is a guard-operated digital visitor register for factories and offices, built on the prototype's screens with most feature flags switched off. It is one codebase, multi-tenant from day one, so adding modules later is configuration and new screens, not a rewrite.

**Goals**

- A guard registers any visitor in about a minute: mobile, OTP, name, purpose, optional host, photo.
- OTP at check-in and at check-out is a client setting, off by default for a new client. Check-out is a lookup by mobile number with a confirm card.
- Host is optional. Approval is optional: choosing a host sends them an SMS link, and the host can approve now, approve from a later time, or reject. The answer is information for the guard and never blocks the visit (decision 0012). The guard recording an approval by phone or in person is not built.
- ID is optional; only the type and last 4 characters (letters or digits) are stored when given.
- Every action is written to an audit trail the client admin can search and export.

**In scope (Phase 1)**

- Guard PIN and OTP login with a shift log, walk-in registration with visitor profiles, on-site list, check-out by mobile
- Host approval page (opened from an SMS link): approve now, approve from a later time, or reject; never mandatory
- Admin dashboard, visitor register with CSV export, host directory, settings, audit log, approval and override reports, guard device list, admin sign-in with an authenticator code
- English and Hindi UI (modern Hinglish wording); SMS templates stay English
- DPDP consent text and automatic retention purge

**Out of scope (later modules)**

QR scan and e-pass, pre-registration, self-service kiosk, emergency SOS and muster, blacklist, message outbox, host app, push notifications, two-level approval, strict (host-only) approval, induction quiz, offline mode. The scope was frozen on 21 December 2026; later changes go through a written change request.

**Accepted change requests**

- 30 December 2026: a light and dark theme with design tokens (slice L1, decision 0020)

**Sizing assumptions (to confirm with the first client)**

| Item | Assumption |
| --- | --- |
| Pilot sites | 1 to 5 |
| Visits per site per day | up to 300 |
| Photo | one per visit, compressed to about 100 KB |
| Retention | Visits 180 days, then purged. Audit trail one year by default, client-adjustable up to three years. Not built yet |

## Architecture and stack

One FastAPI service holds all business rules. The guard app, admin console and host approval page are three front ends of the same React build, and every external service sits behind the API.

*Diagram: One API serves three front doors; data and SMS sit behind it (architecture · 3 front doors, 1 API, 4 services)*

All three front doors call the same API with a signed token; the host page uses a single-use link token instead. Photos and keys never reach the browser directly.

**Stack**

- Backend: Python, FastAPI, Pydantic, SQLAlchemy with Alembic migrations
- Database: PostgreSQL with row-level security
- Frontend: React 18 and Vite, installable as a web app (PWA). All colours, radius, spacing and font stacks are CSS variables in `frontend/src/theme/tokens.css` (decision 0020)
- Auth: JWT access tokens with refresh rotation; PIN hashed with argon2
- Scheduled work: nightly retention purge and audit-chain verification, as a Container Apps job
- Hosting: Azure India region (Container Apps, Static Web Apps, PostgreSQL Flexible Server, Blob Storage, Key Vault)

Later modules (QR scan, kiosk, SOS, blacklist, outbox) are added as new routers and screens behind the same API and the same feature flags, so Phase 1 data and screens do not change.

## Multi-tenancy and data model

Every table carries `tenant_id`. Isolation is enforced twice: the API sets the tenant from the signed token on every request, and PostgreSQL row-level security rejects any row from another tenant even if the application code has a bug.

| Table | Holds | Notes |
| --- | --- | --- |
| `tenants` | client company, sign-in code, plan, retention days, OTP policy, allowed country codes, guard session length, feature flags | settings in one JSON column; flags default off. Built so far, with default and limits: `otp_at_check_in` and `otp_at_check_out` (off), `allowed_country_codes` (`+91`; 1 to 10 codes, the first is the default code), `approval_expiry_minutes` (30; 5 to 1440), `guard_session_hours` (6; 1 to 12). The API role may change these five and nothing else of a client; every other column and key stays with the owner role (decision 0018). Not built: retention days and "override allowed" |
| `sites`, `gates` | factory or office, and its gates | a tenant has one or more sites |
| `users` | guards and admins: role, name, site, registered mobile, PIN hash, active | PIN hashed with argon2; lockout after 5 wrong tries. The API role may add guards and change their name, mobile, site and status, limited to named columns. It never adds an admin, changes these fields of one, or deletes a user (decision 0017) |
| `admin_credentials` | one row per admin: password hash, temporary password expiry, authenticator set-up ID, last code step, wrong-code count | the authenticator's secret is computed, never stored; the app role cannot add a row (decision 0013) |
| `admin_recovery_codes` | HMAC of each recovery code, used and revoked times | 10 per set-up, each works once |
| `hosts` | name, mobile, email, department, active, site (empty for every site) | optional on a visit. The API role may add hosts and change them, limited to named columns, but never delete one (decision 0016) |
| `visitors` | visitor profiles: one or more per tenant and mobile, each with name, company, last visit | not unique on (`tenant_id`, `mobile`): several people can share a mobile, and the guard picks a profile or adds a new person |
| `visits` | the core record, see below | one row per entry |
| `visit_approvals` | one request to a host about a visit: host, state, approve-from time, rejection note, decided time, expiry | at most one per visit; separate from the visit's status |
| `approval_links` | one row for every link sent: host, guard, SHA-256 of the token, SMS status and provider, replaced and used times | the token itself is never stored; no personal data |
| `otp_challenges` | purpose (guard sign-in, visitor check-in or visitor check-out), mobile, HMAC of the code, expiry, attempts, verified time, override reason and note, used time | 5-minute expiry, 3 attempts, code never stored in clear |
| `sms_log` | template, provider, provider message ID, delivery status | drives billing and the delivery report. Not built; for a host link, `approval_links` keeps the provider and whether it accepted the SMS |
| `audit_events` | append-only event trail | see Audit trail |

Also stored: `shifts` (guard, gate, start, end, how it ended: `guard`, `logout`, `expired` or `admin`), `guard_devices` (device, last seen, revoked), `backup_codes` (hashed, single use, expiring), `photo_uploads` (guard, storage path, size, expiry, used time) and `idempotency_keys` (guard, key, request hash, response, expiry). Changes to OTP policy are recorded in the audit trail. Every tenant-owned table, including these, has row-level security.

**`visits` columns**

- Who and where: `visitor_id`, `visitor_name` and `visitor_company` (a snapshot stored on the visit, so history is never overwritten), `site_id`, `gate_id`, `shift_id`, `visitor_type` (`visitor`, `vendor`, `contractor`, `delivery`, `interview` or `other`; checked by the app, not the database), `purpose`, `host_id` (nullable)
- Status: `checked_in`, `checked_out` (only `checked_in` counts as on site). A visit with a host is `checked_in` at once; the host's answer is not a visit status
- Approval: kept in `visit_approvals`, not on the visit: `state` (`pending`, `approved`, `approved_from`, `rejected`, `expired`), `approve_from`, `note` (rejection only), `decided_at`, `expires_at`. A visit without such a record has the state `none`. The visit's own `approval_method` is `host_link` if a host was asked, otherwise `none`; its `guard_…` values are reserved for a guard's approval, which is not built
- Verification: `otp_status_in` and `otp_status_out`, each one of `verified`, `overridden`, `failed`, `not_required`; `otp_verified_at`, `otp_override_reason`, `otp_override_note` for the entry, and `otp_out_verified_at`, `otp_out_override_reason`, `otp_out_override_note` for the exit
- Evidence: `photo_path` in blob storage, `photo_out_path` (only after an override at check-out), `id_type` and `id_last4` (both nullable), `consent_version`, `consent_at`
- Movement: `check_in_at`, `check_out_at`, `check_out_by`, `check_out_gate_id`, `check_out_shift_id`, `check_out_method` (`mobile_lookup`, `force_out`), `force_out_reason` (`left_unseen`, `otp_not_possible`, `duplicate_entry`, `other`), `force_out_note` (required for `other`, and always from an admin). An admin's force-out has no exit gate or shift (decision 0019)

**Indexes**

- (`tenant_id`, `check_in_at` descending) for the register; with `site_id` for its site filter, and with `visitor_id` for a search by full mobile
- (`tenant_id`, `check_out_at`) for closed visits; `audit_events` by time and by the record they touch
- a partial index on `status = 'checked_in'` for the on-site list
- a unique partial index on (`tenant_id`, `site_id`, `visitor_id`) where `status = 'checked_in'`: one open visit per visitor and site (decision 0011)
- (`tenant_id`, `mobile`) on `visitors` for check-out lookup

**Privacy choices**

- Mobile is stored as given because check-out lookup and SMS need it; the API never returns it to a guard.
- Full ID numbers are never stored. Photos are stored privately and served through the API, which audits every view (decision 0014).
- A nightly job deletes visits, photos and visitor rows older than the tenant's retention period, and logs the purge in the audit trail.

## Visit lifecycle, OTP and guard override

Where the client requires OTP, a visit starts with an OTP to the visitor's mobile. A guard override is the only way past a required OTP, and it is always recorded and visible to the client. Where OTP is off, the step is skipped and the visit records the status not required.

*Diagram: The OTP always runs; the guard override is a recorded exception (entry verification · OTP, resend, override)*

A wrong code sends the guard to Resend; only after two sends can he override, and the override flags the visit for the admin.

**OTP rules**

- Six-digit code, valid 5 minutes, 3 wrong attempts and the code is dead. Stored only as an HMAC.
- Limits per mobile (5 an hour) and per device (60 an hour) stop abuse of `/otp/send`. They are separate from the guard sign-in limits.
- An OTP token is good for one visit, by the guard who asked for it. See decision 0009.
- A returning visitor gets a fresh OTP on every visit when OTP is required. After the mobile is entered (and verified when OTP is on) the guard sees the profiles stored for it and picks one or adds a new person; with OTP off, names only are shown, with no visit history. Each visit keeps its own snapshot of name and company.

**Override rules**

- Offered after two sends, or 60 seconds after the first send, without a verified code; the server enforces it.
- Reason codes: `sms_not_received`, `phone_off_or_no_signal`, `other`. A note is required; the photo is mandatory. The override exists only where the client requires OTP, and is allowed by default whenever OTP is required.
- The visit stores `otp_override_reason`. The admin dashboard shows today's overrides, for all sites or one, the overrides report shows up to 92 days with reason and note, and the audit trail records `otp.override`.
- The mobile number is still required, because check-out is a lookup by mobile.

**After verification**

1. The guard enters name, company, visitor type and purpose, an optional host and optional ID (type and last 4 characters), and takes the photo (uploaded first and referenced by a token). The visitor accepts the consent text before the photo.
2. Choosing a host asks them for approval by SMS link. The visit is `checked_in` at once and stays so whatever the host answers: the approval is a separate record, and it never blocks check-in, check-out or force-out (decision 0012). On the link the host can approve now, approve from a later time (at most 24 hours ahead), or reject with an optional note. The guard sees the answer and decides; the system does not tell the visitor. The guard can send the link again while the request is pending or after it expired. A host without a mobile is stored on the visit but not asked.
3. The guard's screen shows the pass summary (name, photo, gate, time, and the host with the state of the approval). A QR or printed pass is a later module.
4. The guard finds all requests for visitors still inside under "Waiting for host". A request with no answer becomes `expired` after the client setting `approval_expiry_minutes` (default 30, from 5 to 1440). There is no job for this yet: expiry is applied when a record is read or used. The time is fixed at each send, so a change of the setting applies to later links only.
5. At the exit the guard types the visitor's mobile and sees a confirm card: photo, name, company, host and check-in time. If several people with that mobile are inside, the guard picks one. Any gate of the site will do; the exit gate and shift are stored. Where the client requires OTP at check-out, the visitor enters an OTP first; an override also needs a new photo. The visit becomes `checked_out` through a conditional update, so a second check-out of the same visit fails. If a visitor left unseen or cannot receive the OTP, a guard or an admin can force the visit out, always with a reason.
6. A visitor who is inside a site cannot be checked in there again until that visit is closed. They may be inside two sites of one client, and a guard sees and closes visits at their own site only. See decision 0011.

| Status | Meaning | Next |
| --- | --- | --- |
| `checked_in` | inside the site | `checked_out` |
| `checked_out` | has left | none |

Cancelling a visit is not built. The approval has its own states:

| Approval state | Meaning | Next |
| --- | --- | --- |
| `none` | nobody was asked: no host, or a host without a mobile (there is no record) | none |
| `pending` | waiting for the host | `approved`, `approved_from`, `rejected`, `expired` |
| `approved` | the host agreed | none |
| `approved_from` | the host agreed from a later time | none |
| `rejected` | the host declined, perhaps with a note | none |
| `expired` | no answer in time | `pending`, when the guard sends a new link |

A decision on an expired, replaced or used link, or after the visitor has left, is refused and changes nothing. Every transition is a conditional update, and each gate action takes an `Idempotency-Key`, so a retry on a weak connection never repeats it.

## Audit trail

The audit trail is a Phase 1 feature because it is what lets a client check every action at the gate. It is append-only and tamper-evident: any edited row, broken link or gap shows up when the chain is verified, and deletion of the newest events is caught by the daily anchoring below. See decision 0006.

**Design**

- One row per event in `audit_events`: time, tenant, a per-tenant sequence number, site, actor type and ID (empty for a system actor), action, the record it touches, the previous hash and its own hash, and a JSON `payload` field of ids and codes only; for a settings change it holds the setting name and its old and new value, and for an export the row count and the days it covers. Device and IP are not stored.
- Actor types are `guard`, `admin`, `host_link` (a host acting from an SMS link) and `system`.
- The application's database role has INSERT and SELECT only on this table, and a trigger rejects UPDATE and DELETE. Only the retention job, running as a separate role, may delete rows past their retention date.
- Each row stores `prev_hash` and `hash` (SHA-256 over the previous hash and the row's canonical content), chained per tenant. A nightly job and an admin "verify" button recompute the chain and report the first broken row.
- Events store ids and codes only, never mobile numbers, names, free-text notes, photos or ID characters, so the audit trail can be kept longer than the visit records. The retention period for audit rows will be a tenant setting (not built yet); the default is one year, and a client can set up to three years.
- Events are written in the same database transaction as the change they describe, so an action cannot succeed without its trail.
- Anchoring: a daily copy of each tenant’s chain head is written to write-once storage outside the main database, so a rewritten chain no longer matches. When the purge job deletes old rows it stores a checkpoint hash, and verification starts from that checkpoint. Audit payloads hold no personal data.
- Changes to OTP policy and other settings are audited with the old and new values, one event for each setting that really changed, by an admin or by `vp`. They take effect immediately for every visit, including visitors already inside. Two do not reach back: a link already sent keeps its time, and a guard already signed in keeps the end of the session. These events have no site, so the audit screen shows them under "All sites".

**Events recorded**

| Group | Actions |
| --- | --- |
| Sign-in | `auth.login`, `auth.login_failed`, `auth.lockout`, `auth.logout` |
| OTP | `otp.sent`, `otp.verified`, `otp.failed`, `otp.override` (with reason) |
| Visit | `visit.created`, `visit.checked_in`, `visit.checked_out`, `visit.force_out` |
| Approval | `approval.link_sent`, `approval.link_resent`, `approval.approved_by_host`, `approval.approved_for_later`, `approval.rejected_by_host`, `approval.expired` |
| Admin data | `host.created`, `host.updated`, `host.disabled`, `user.created`, `user.updated`, `user.disabled`, `user.enabled`, `settings.changed` |
| Data handling | `export.csv` (who, row count and days), `visit.viewed` (an admin opened a visit), `photo.viewed` (for an admin with `entry` or `exit`), `purge.run` (counts), `audit.verified` (result, events checked and the first broken event) |

Added events: `shift.started`, `shift.ended` (with how it ended), `auth.backup_code_issued`, `auth.pin_reset`, `auth.pin_changed`, `device.revoked`, `auth.password_changed`, `auth.password_reset`, `auth.totp_enrolled`, `auth.totp_reset`, `auth.recovery_code_used`, `tenant.created`, `site.created`, `gate.created`. `settings.changed` carries the old and new value of every setting. Not built: `approval.recorded_by_guard`, `visit.cancelled`.

**Admin screen**

Filter by date range, site, action, what the event is about and actor; search by part of the name of the guard, admin or host who acted, or by a full ID such as a visit's or a gate's; open a visit to see its full timeline; export the filtered rows to CSV; verify the chain. Viewing photos, exporting and verifying are themselves audited; opening the audit screen, the dashboard or a report is not.

## API list

A FastAPI service under `/api/v1`. The tenant and role always come from the signed token, never from the request body. FastAPI generates the OpenAPI spec, which the frontend and any client integration use as the contract.

| Area | Method and path | Who | Purpose |
| --- | --- | --- | --- |
| Auth | `POST /auth/login` | guard | user code + PIN + device ID, then an OTP step; returns short-lived access token and refresh token |
| Auth | `POST /auth/refresh`, `POST /auth/logout` | guard | rotate or revoke the session |
| Admin sign-in | `POST /admin/auth/login` | admin | company code + login + password; returns a pending token and the `next` step: `set_password`, `set_up_totp` or `code` |
| Admin sign-in | `POST /admin/auth/password` | admin | replace a temporary password |
| Admin sign-in | `POST /admin/auth/totp/start`, `/confirm`, `/finish` | admin | a new authenticator secret; check its first code and show 10 recovery codes; turn it on and sign in |
| Admin sign-in | `POST /admin/auth/verify` | admin | the authenticator's code or a recovery code; returns the tokens |
| Admin sign-in | `POST /admin/auth/refresh`, `POST /admin/auth/logout` | admin | rotate or revoke the admin's session |
| Admin | `GET /admin/me` | admin | name, client, session end and recovery codes left |
| OTP | `POST /otp/send` | guard | send OTP to a mobile; rate limited. All three OTP calls take a `purpose`, `check_in` (default) or `check_out`; for check-out the visitor must be inside |
| OTP | `POST /otp/verify` | guard | check code; returns a 15-minute `otp_token` bound to that mobile |
| OTP | `POST /otp/override` | guard | reason code + note; returns an `otp_token` flagged as overridden |
| Visitor | `POST /visitors/lookup` | guard | profiles for a mobile. Where OTP is required it needs a valid `otp_token`, and company is shown only after a verified OTP, not after an override. Names only where OTP is off. Each profile says whether that person is already inside this site, since when and at which gate. The mobile is in the body because access logs print URLs |
| Visit | `POST /photos` | guard | upload the compressed JPEG (500 KB at most); returns a token for one visit, valid 1 hour |
| Visit | `POST /visits` | guard | create the visit from the photo token, the `otp_token` where required, and the form; needs an open shift; 409 `already_checked_in` if the visitor is inside this site; always returns `checked_in`. With an optional `host_id` it also sends the host a link; the reply does not hold the approval state |
| Approval | `POST /hosts/search` | guard | the active hosts of the guard's site by name: ID, name and department, never the mobile. All of them without a search text. The text is in the body because it may be a mobile |
| Approval | `GET /visits/{id}/approval` | guard | the state, note, approve-from time and SMS status of one visit |
| Approval | `GET /visits/approvals` | guard | the requests in one `state` (default `pending`) for visitors still inside the guard's site, newest first. Cursor pages |
| Approval | `POST /visits/{id}/resend-link` | guard | send a new link and stop the old one, also after expiry; takes an `Idempotency-Key`. 429 `link_resend_too_soon` within 60 seconds, 429 `link_limit_reached` after 5 links for the visit or 30 for the host in an hour |
| Gate | `GET /visits/on-site` | guard, admin | everyone currently inside; for a guard, at their own site. Name, company, type, entry gate and time, never the mobile. Cursor pages. The admin's part comes with admin sign-in |
| Check-out | `POST /checkout/lookup` | guard | the confirm cards of a mobile's open visits at the guard's site; needs an `otp_token` where OTP at check-out is on |
| Check-out | `GET /visits/{id}/photo` | guard | the entry photo for the card; open visits at the guard's own site only (audited) |
| Check-out | `POST /visits/{id}/check-out` | guard | close the visit, with the visitor's mobile, the `otp_token` where required, and a new photo after an override; needs an open shift |
| Check-out | `POST /visits/{id}/force-out` | guard | close with a reason code, and a note for `other`; no OTP |
| Host link | `POST /approval-link/view`, `POST /approval-link/decide` | host (no login) | view the request; approve, approve from a time, or reject with a note. The token is in the body, never in the URL; one decision per link |
| Admin | `GET /admin/dashboard` | admin | today's six numbers and the check-ins of each hour, for all sites or one |
| Admin | `GET /admin/reports/approvals`, `GET /admin/reports/overrides` | admin | counts by state or by reason code over at most 92 days, for all sites or one, with the rows behind them. Cursor pages |
| Admin | `GET /admin/filters` | admin | the sites, gates and users for the filters, inactive ones too, and the offset of the admin's clock |
| Admin | `POST /admin/hosts/search` | admin | all hosts of the client by name, inactive ones too, for the host list and the register's host filter. Optional site (its own hosts and those of every site) and active state. Only the last 4 digits of the mobile. Cursor pages |
| Admin | `GET /admin/hosts/{id}` | admin | one host, with the email and only the last 4 digits of the mobile |
| Admin | `POST /admin/hosts` | admin | add a host (audited). `site_id` is required, null for every site. 404 `site_not_found` for an inactive or foreign site; 409 `host_mobile_in_use` with the other host's ID, name and active state, until sent with `confirm_duplicate` |
| Admin | `PATCH /admin/hosts/{id}` | admin | change only the fields sent, also switch off and on (audited, one event per changed field). The same refusals |
| Admin | `POST /admin/visits/search` | admin | the register, newest first: filters and search in the body, because the search can be a name or a mobile and access logs print URLs. Only the last 4 digits of the mobile. Cursor pages |
| Admin | `GET /admin/visits/{id}` | admin | one visit with the full mobile, approval, overrides and timeline (audited) |
| Admin | `GET /admin/visits/{id}/photo/entry`, `/exit` | admin | the photo itself, as JPEG (audited) |
| Admin | `POST /admin/visits/{id}/force-out` | admin | close an open visit at any site of the client, also a switched-off one, with a reason code and always a note; takes an `Idempotency-Key` (audited). 422 `note_required`, 409 `visit_not_open`, 404 `visit_not_found` (decision 0019) |
| Admin | `POST /admin/visits/export` | admin | the visits of the same filters as CSV, with full mobiles (audited). The last column, "Closed by admin", names the admin who forced the visitor out. 422 `export_too_large` above 50,000 rows, 429 `export_busy` while two others run |
| Admin | `POST /admin/users/search` | admin | the client's guards by name, those switched off too: search by name or user code, optional site and active state. Only the last 4 digits of the mobile. Cursor pages. Admins are never found by this or the next five |
| Admin | `GET /admin/users/{id}` | admin | one guard: the open shift, a lock, a temporary PIN not yet changed, and whether they are the last active guard of the site |
| Admin | `POST /admin/users` | admin | add a guard (audited); returns the temporary PIN, shown once. 409 `user_code_in_use`; 409 `guard_mobile_in_use` with the other guard's ID, name and active state, until sent with `confirm_duplicate`; 404 `site_not_found` for an inactive or foreign site |
| Admin | `PATCH /admin/users/{id}` | admin | change only the name, mobile or site sent (audited, one event per changed field). Another site ends the sessions and the open shift. The same refusals for the mobile and the site; 409 `last_active_guard` for moving the last active guard of a site, until sent with `confirm_last_guard` |
| Admin | `POST /admin/users/{id}/disable`, `/enable` | admin | switch a guard off, which ends the sessions, the open shift and an unused backup code at once, or on again (audited). `last_active_guard` as above for switching off |
| Admin | `POST /admin/users/{id}/reset-pin`, `/backup-code` | admin | a new temporary PIN, or a one-time code in place of the OTP; each is shown once (audited) |
| Admin | `GET /admin/devices` | admin | the phones that guards signed in on, one row per guard and phone. Filters: guard, site, blocked or not. Cursor pages |
| Admin | `POST /admin/devices/{id}/revoke` | admin | block the phone for every guard of the client, ending the sessions on it and the open shifts of guards signed in on it (audited) |
| Admin | `GET /admin/settings` | admin | each setting with its value, default and limits, and the display time offset, which is read-only |
| Admin | `PATCH /admin/settings` | admin | change one or more settings, all or none, each with `expected_value`, the value the admin saw (audited, one event per changed setting). 422 `setting_invalid` with the setting and a reason; 409 `setting_changed` with the first setting that differs and its current value. A setting that already has the new value is left alone |
| Admin | `POST /admin/audit/search` | admin | the audit trail, newest first, over at most 92 days: filters and search in the body, because the search can be a name. Cursor pages |
| Admin | `POST /admin/audit/export` | admin | the events of the same filters as CSV (audited). The same limits and refusals as the register's export |
| Admin | `POST /admin/audit/verify` | admin | check the next 5,000 events of the chain, from the start or from a signed position (audited when the run ends or finds a break). 422 `audit_position_invalid` for a position older than 1 hour |
| Ops | `GET /healthz`, `POST /webhooks/sms/{provider}` | system | health check and delivery receipts |

**Changes after the architecture review**

- Guard sign-in adds an OTP step (`POST /auth/otp/send`, `POST /auth/otp/verify`), or a one-time backup code issued by an admin (`POST /admin/users/{id}/backup-code`); `POST /admin/users/{id}/reset-pin` resets a PIN.
- `POST /shifts/start` (picks the gate) and `POST /shifts/end`; every visit stores its shift.
- `GET /gates` returns the ID and name of the active gates at the signed-in guard's own site, the same gates `POST /shifts/start` accepts. The list is short, so it has no pagination. `GET /me` returns the guard's name and open shift (gate and start time), or no shift. Both are for guards only, read-only and not audited.
- `POST /photos` uploads the photo first and returns a token that `POST /visits` references. Unused uploads are deleted by a cleanup job.
- `POST /visitors/lookup` returns the profiles for a mobile; `POST /visits` takes a profile ID or a new person. Without an ID, the same mobile and name reuses the profile.
- Not built: `POST /visits/{id}/approve` (a guard's approval by phone or in person) and `POST /visits/{id}/cancel`.
- The host decision accepts `approve_from` (a later time, at most 24 hours ahead) as well as approve and reject.
- `GET /admin/reports/approvals` counts by state only, and `GET /admin/reports/overrides` by reason code, both filterable by date and site. Any further breakdown of the approvals is a wishlist item (decision 0015).
- `GET /admin/devices` and `POST /admin/devices/{id}/revoke` list devices and block a phone for the whole tenant.
- Every guard request except sign-out checks that the guard, the client and the session are still active; otherwise 401 `session_ended` (decision 0017).
- `POST /auth/change-pin` replaces a temporary PIN. See decision 0007 for guard sign-in.
- OTP at check-out applies when the client policy requires it. Every status change is a conditional update.

**Who may do what**

| Action | Guard | Admin | Host link | System |
| --- | --- | --- | --- | --- |
| Register a visit, check in, check out | yes | no | no | no |
| Send or resend the host link | yes | no | no | no |
| Approve with a method and note (not built) | yes | no | no | no |
| Approve now, approve from a later time, or reject | no | no | yes | no |
| Cancel a visit (not built) | yes | yes | no | no |
| Force a visit out, with a reason | yes, at own site and on shift | yes, at any site, always with a note | no | no |
| OTP override, where OTP is required | yes | no | no | no |
| Start and end a shift | yes | only end one, by switching off or moving the guard, or blocking the phone | no | no |
| Register, reports, audit log, exports | no | yes | no | no |
| Change the client's settings | no | yes | no | no |
| Add and change hosts and guards, switch them off and on; reset PINs, make backup codes, block phones | no | yes | no | no |
| View a photo (audited) | open visits at own site only | yes | no | no |
| Purge, chain verification and anchoring, expire stale requests | no | no | no | yes |

**Conventions**

- `POST /visits`, resend-link, check-out and force-out take an `Idempotency-Key` header, so a retry on a weak connection never repeats them. The same key with another body is refused with 409.
- Mobiles are normalised to E.164 on input (for example +919876543210). A number typed without a country code takes the first of the client's allowed codes; a code that is not allowed is refused. Errors use one JSON problem format with a stable `code` the frontend translates.
- Lists use cursor pagination. Rate limits apply per mobile, per device and per tenant, tightest on `/otp/send`.
- A host link is `https://<app>/a/#<token>`. Browsers never send the part after the # to a server, so access logs cannot hold it. The token is 128 random bits, stored as a SHA-256 hash, and works for one decision. It expires after `approval_expiry_minutes` (default 30, from 5 to 1440) and stops working when a new link is sent, the host is disabled or their mobile changes.

## SMS provider interface and fallback

The application never calls a provider directly. It calls one interface, so MSG91 and Fast2SMS (the two to trial) are interchangeable by configuration, and a failing provider cannot stop the gate.

```python
class SmsProvider(Protocol):
    name: str
    async def send(self, to: str, template: str, params: dict) -> SendResult: ...
    def parse_receipt(self, payload: dict) -> DeliveryReceipt: ...
```

**Routing rules**

- One primary (`SMS_BACKEND`) and an optional fallback (`SMS_FALLBACK_BACKEND`), MSG91 or Fast2SMS, chosen in the environment for all clients. A choice per client is not built. Credentials sit in Azure Key Vault, never in the database or the repository.
- The primary gets 5 seconds. If it fails or is slower, the same message goes to the fallback, which gets another 5. Only a provider's documented success counts as sent. This holds for OTPs and host links; a link goes out after the check-in is saved, so the guard never waits for it.
- Both adapters are written from the providers' documentation and are unproven until the provider trial. Fast2SMS gets Indian numbers only.
- If no delivery receipt arrives within 30 seconds, the guard's screen enables **Resend**. A resend goes through the other provider. A challenge allows at most 3 sends. This is for visitor OTPs; guard sign-in has no resend button (decision 0008).
- Not built: a circuit breaker that marks a provider down for 5 minutes after 5 consecutive failures. The trial shows whether it is needed.
- Not built: delivery receipts at `POST /webhooks/sms/{provider}`, which would update `sms_log`.

**Templates**

Two DLT-registered templates, both English: `otp_entry` and `approval_request`. The host's SMS holds the site name and the link only, never the visitor's name or mobile. Hindi text is not used in SMS because it splits into 70-character messages and costs more. Register the sender ID and templates with both providers before the first pilot, since approval can take a day or two.

**What the one-week provider trial measures**

The admin report shows, per provider and per operator (Jio, Airtel, Vi): messages sent, delivered percentage, median and 95th-percentile delivery time. Pick the primary on those numbers from real gate locations, not on price.

**Cost tracking**

`sms_log` counts messages per tenant per month. This feeds the visit bundle in pricing and a monthly usage statement for each client.

## Security, privacy and DPDP

The client is the data fiduciary and Craquant is its processor. The contract should say so, and the product should make the client's obligations easy to meet.

**Application security**

- Guard sign-in is user code plus PIN plus an OTP to the guard’s registered mobile, bound to a device ID, with lockout after 5 wrong attempts. The prototype's bare 4-digit PIN is not enough on its own.
- Short-lived access tokens with refresh rotation. Every guard request except sign-out also checks in the database that the guard and the client are active and the session is live. So switching a guard off, moving them, a PIN reset, a blocked phone and a suspended client count at once (decision 0017).
- Input validation on every endpoint (Pydantic), parameterised queries only, and rate limits on OTP, login and host-link endpoints.
- HTTPS only, HSTS, strict CORS to the app's own origin, and security headers on the frontend.
- Photos are uploaded through the API, stored in a private container, and read only through the API, which checks the role and audits every view (decision 0014).
- Secrets in Key Vault; database and blob storage encrypted at rest by Azure; backups encrypted.
- Admin sign-in is a password plus an authenticator code every time, with 10 one-time recovery codes. An admin's session lasts 8 hours at most and ends after 30 minutes without use (decision 0013). Guard sessions last 6 hours by default and end at sign-out. The client setting `guard_session_hours` makes that 1 to 12 hours, from each guard's next sign-in (decision 0018). An admin can switch a guard off, block a phone, reset a PIN or issue a backup code.

**DPDP obligations and how the product meets them**

| Obligation | Product behaviour |
| --- | --- |
| Notice and consent | Consent text shown and accepted before the photo is taken; `consent_version` and time stored on the visit |
| Purpose limitation | Only name, mobile, optional company, photo, optional ID type and last 4 characters are collected |
| Storage limitation | Visit retention days per tenant (default 180); audit retention one year by default, up to three; nightly purge of visits, photos and visitor rows; purge logged |
| Access and correction | Admin can search a person by mobile, export their records, and delete them on request (audited) |
| Security safeguards | Controls above; audit trail; role separation between guard and admin |
| Breach handling | Written incident procedure with contacts and a client notification template, agreed before the first pilot |
| Grievance | Client's grievance email shown on consent text and settings (already in the prototype) |

The exact legal wording of the consent text, the data processing agreement and the retention defaults should be reviewed by a lawyer before the first paid client. This design makes them configurable but does not replace that review.

**Before enterprise clients**

Expect a request for a penetration test report and a security questionnaire. Budget for an external test once Phase 1 is stable, and keep dependency scanning and automated tests in CI from week one.

## Changes from the prototype frontend

The React 18 and Vite frontend is kept. The Node and Express backend in the prototype is a mock and is replaced by the FastAPI service. Most frontend work is wiring, trimming and the new check-out and audit screens.

| Area | Change |
| --- | --- |
| API client (`api.js`) | Point at `/api/v1`; generate a typed client from the OpenAPI spec; attach tokens, refresh on 401, send `Idempotency-Key` on visit creation |
| Routes | Hide later-module routes (Scan, E-Pass, Pre-register, Kiosk, SOS, Blacklist, Outbox) behind feature flags that default off; code stays in the repository |
| Walk-in form | Order: mobile, OTP (when required), profile pick or new person, consent and photo, details with an optional host. ID fields optional (type and last 4). A host with a mobile is sent a link, which can be sent again from the pass or from "Waiting for host" |
| OTP override | Only where OTP is required: after two sends or 60 seconds, show Override with reason codes and a note; photo becomes mandatory |
| Check-out | New screen: type mobile, see the confirm card, pick the visit if several are open; an OTP step where the client requires it. Force out with a reason is available to guards and admins |
| Host approval | Public route `/a/`, with the token after the #. The page removes the token from the address bar before showing anything and keeps it in memory only. Approve now, approve from a later time (30 minutes, 1 hour, 2 hours or a picked time), or reject with an optional note. No login, mobile-first, one decision per link |
| On-site list and approvals | Refresh every 30 seconds while open, with a refresh button; one waiting request refreshes every 5 seconds until it is answered or expires. The on-site list filters by name only, no search by visit ID; no websockets in Phase 1 |
| Admin audit | Extend the existing screen: filters, visit timeline, CSV export, integrity verify |
| Settings | Built: OTP at check-in and check-out, allowed country codes, guard session length, approval expiry. Not built: override allowed, retention days, language, grievance email, override reasons. SMS provider and keys are internal to Craquant, not tenant-editable |
| Language | English and Hindi switch; rewrite `hi.js` in modern Hinglish (the wording in the screen reference); API error codes map to translation keys |
| Theme | System, Light or Dark, in a dropdown beside the language switch on the guard screens and the host's page, and beside "Sign out" in the admin header; none on the admin sign-in screens. System is the default. Only `light` or `dark` is stored in the browser (decision 0020) |
| Photo capture | Camera through the browser, compress on the device to about 100 KB, retry on weak network with a visible queue banner |
| Delivery as an app | Installable web app (PWA) on the guard's Android phone or tablet; no native app in Phase 1 |
| Tests | Playwright end-to-end tests for the normal visit, host-link approval, OTP override and check-out by mobile |

New screens after the review: shift start (pick a gate) and end, profile picker, host approval with a wait time, approval and override reports, guard device list, backup code and PIN reset.

**Guard screens (built in slices 2b, 3b and 4b, under `/guard`)**

| Screen | What it does |
| --- | --- |
| Sign-in | Company code (remembered on the device after a successful sign-in), user code, and PIN on a large on-screen pad. Needs a connection |
| One-time code | The 6-digit OTP, or a backup code. Opens on the backup code when no OTP could be sent. No resend: Back and the PIN send a new OTP |
| Change PIN | Only with a temporary PIN: the current PIN, then the new one twice. Only this and sign-out are possible |
| Pick a gate | The gates from `GET /gates`; tapping one starts the shift. Skipped when a shift is already open |
| Home | "New visitor", "Check out", "Who is inside", "Waiting for host", guard, gate, shift start, and "End shift and sign out" |
| Visitor's mobile | One number; the lookup then decides what comes next |
| Visitor's OTP | Only when the server asks for it. The 6-digit OTP, "Send code again", and "Continue without OTP" (reason and note) once the override is open |
| Who is it? | The profiles stored for the mobile, or a new person. Skipped when there are none |
| Visitor's photo | The notice and its tick box, then the phone's camera, a preview and "Take again" |
| Visitor's details | Name, company, visitor type, purpose, optional ID type and last 4 characters, optional host, and "Check in" |
| Whom to meet? | Opened from the host button on the details, and goes back to them. Search by name, or "No host" |
| Visitor pass | "Checked in" and a ticket: photo, name, company and the "Inside" badge, then host, purpose, the last 4 digits of the mobile, check-in time and gate. The mobile, company and purpose come only from the entry in memory. Then "Next visitor". With a host also the state of the approval, the host's note, the SMS status and "Send the link again" |
| Waiting for host | The requests for visitors still inside, one state at a time, opening on those that wait. Each opens a screen with the host's answer |
| Checked out | "Checked out" and a ticket: name, company and the "Left" badge, then exit gate and time. Then "Check out another" |

Under the header, every screen during a shift names the gate. A status always has a word and an icon, never only a colour: "Inside" is a green badge and "Left" a grey one; approved is green, waiting, "wait until" and expired are amber, and rejected is red. The card confirmed before a check-out is a ticket as well. See decision 0021.

**Admin screens (slices 5a, 5b-1, 5b-2 and 5c-1 to 5c-3, under `/admin`)**

| Screen | What it does |
| --- | --- |
| Admin sign-in | Company code, login and password |
| Choose your password | Only with a temporary password: the new one twice |
| Set up your authenticator | A QR code drawn in the browser, with the setup key and the link as text; then the app's first code |
| Save your recovery codes | The 10 codes, shown once, with Copy and "I saved them" |
| Enter your code | The app's 6-digit code, or a recovery code |
| Frame | Around every screen after sign-in: name, client, menu, site filter, theme and sign-out. The menu is Dashboard, Visits, Hosts, Guards, Reports, Audit and Settings, and wraps on a phone. Warns when 3 or fewer recovery codes are left. The site filter stays on the current screen, but an open visit, host or guard goes back to its list |
| Dashboard | The first screen, at `/admin`: visits today, inside now, check-outs today, forced out today, waiting for a host and without OTP today, then the check-ins of each hour as bars with their numbers. Visits, inside now, waiting for a host and without OTP link to the rows behind them. Check-outs and forced-outs have no link, because the register filters by check-in time. A Refresh button only |
| Visits | The register, at first the last 7 days: cards on a phone, a table on a wide screen. Filters for days, site, gate, status, visitor type, host's answer and host; search by name, company, last 4 digits or full mobile. "Load more", Refresh and "Export CSV". A visit that an admin forced out is marked "by admin" |
| Visit | Full mobile, entry, exit, overrides, the host's answer with every link sent, and the timeline. Photos load only on "Show entry photo" or "Show exit photo". An open visit has "Force out": a form with the visitor's name and check-in time, a warning, a reason and a required note. Afterwards the page shows which admin closed the visit, the reason and the note |
| Hosts | All hosts by name, with department, site or "All sites", the last 4 digits of the mobile, and active or switched off. Search by name and a state filter, sent with "Show hosts"; "Load more" and Refresh |
| Add host | Name, mobile, email, department and site. The site must be chosen, and "All sites" is a choice of its own. If another host has the mobile, the screen names them and offers "Save anyway" |
| Host | The details, of which only the changed ones are sent; "Replace number", with the new number typed in full; "Switch off" and "Switch on", which ask first |
| Guards | The first of two tabs, Guards and Devices, which keep each other's filters. All guards by name, with user code, site, the last 4 digits of the mobile, and active or switched off. Search by name or user code and a state filter, sent with "Show guards"; "Load more" and Refresh |
| Add guard | User code, name, mobile and site, which must be chosen. Then the guard's page shows the temporary PIN, once. If another guard has the mobile, the screen names them and offers "Save anyway" |
| Guard | Shift, lock and temporary PIN; the details and "Replace number", as for a host; "Reset PIN" and "Backup code", each shown once; "Switch off" and "Switch on". All but a plain change of details or number ask first. A move or switching off warns if no other guard of the site is active |
| Devices | A row for each guard and phone: site, the first part of the phone's ID, last used, blocked or not. Filters for the guard and blocked or not, sent with "Show devices". "Block phone" asks first; there is no undo |
| Reports | Two tabs, host approvals and OTP overrides: days, totals by answer or by reason, and the rows with "Open visit". The overrides show the guard's note and whether there is a photo, but not the visitor's name |
| Audit trail | The events in words, at first the last 7 days, with filters, search, "Load more", Refresh and "Export CSV". "Verify chain" shows how far it is and the first broken event, with Stop and Continue; it pauses after each request for as long as that took, to leave room for the gate |
| Settings | OTP, mobile numbers and times, each with its value, default and limits, and the time offset, shown only. They apply to all sites, whatever the site filter says. "Save changes" sends only what was edited. Turning an OTP on or off, removing a country code and another default code ask first, with what follows. If somebody else changed a setting meanwhile, the screen shows the new value and keeps the other edits |

The filters stay in the address, so reload and Back work; the search text stays in memory only. Nothing refreshes by itself, because that would keep an unattended session open. Days and times follow `DISPLAY_UTC_OFFSET_MINUTES` (default 330, India), whatever the computer is set to; stored times stay UTC. A range covers at most 366 days in the register, and 92 for an export, a report or the audit trail; only a search by full mobile needs none. The lists of hosts, guards and devices have no days. Temporary PINs and backup codes are kept in memory only and are gone when the admin leaves the page. See decisions 0014 to 0019.

The admin screens are in English only for now; their texts are in `src/i18n/admin.en.js`.

An English and हिन्दी switch is on every guard and host screen and is remembered on the device. While the app asks the server where the guard is up to, it shows a short loading screen with a retry button if that fails. Session handling is in decision 0008, and visitor entry in decision 0010.

## Deployment and environments on Azure India

Everything runs in an Azure India region so visitor data stays in the country. The setup is deliberately small: one API container, one database, one storage account. Expected running cost is roughly ₹4,000 to ₹7,000 a month at pilot scale (estimate; the Azure cost model for 1, 3 and 5 sites replaces it before the demo).

| Component | Choice | Note |
| --- | --- | --- |
| API | Azure Container Apps, minimum 1 replica | no cold start at the gate; scale out on load later |
| Frontend | Azure Static Web Apps | static build with managed TLS and custom domain |
| Database | PostgreSQL Flexible Server, burstable tier | automated backups with point-in-time restore; no high-availability replica in Phase 1 |
| Photos | Blob Storage, private container | lifecycle rule as a second safety net for retention |
| Secrets | Key Vault | SMS keys, JWT signing keys, HMAC pepper |
| Observability | Application Insights and Log Analytics | request traces, errors, custom metrics for OTP delivery |
| Registry | Azure Container Registry | one image per release |

**Environments**

- Development (local for now): Docker Compose with PostgreSQL and a fake SMS provider that prints the OTP. A shared Azure dev environment is added later when a team needs it.
- QA (was Staging): small shared copy, used for testing, provider trials and client demos.
- Production: separate resource group and credentials. No production data in QA.

See decision 0005.

**Pipeline**

GitHub Actions runs lint, unit tests, Playwright tests, dependency and secret scanning, then builds the image. Code is promoted from the `dev` branch to `qa` to `main`: a merge to `qa` deploys to QA, and a merge to `main` waits for a manual approval before it deploys to production. Database changes are Alembic migrations run as a release step. Infrastructure is written in Bicep so an environment can be rebuilt from the repository.

**Alerts to set before the first pilot**

- Uptime check on `/healthz`, 5xx rate, database storage and connections
- OTP delivery 95th percentile above 20 seconds, or delivery rate below an agreed floor
- Override rate per site per day (a rising number means an SMS problem or misuse)

**Backup drill**

Restore the database from backup into QA once before launch and record the time it took. A backup that has never been restored is not yet a backup.

## Build plan

The plan is 13 to 14 weeks for one full-time developer to reach a live pilot site: foundations 2, core gate flow 3, approval and SMS 2, admin and audit 2, security and hardening 2, simulated gate test 1, pilot 1 to 2. With founders working part-time around other commitments, plan on roughly double the calendar time. The diagram below is the earlier 12-week version, without the separate security block and gate test.

*Diagram: Twelve weeks from foundations to one live pilot site (build plan · 6 phases, 12 weeks)*

Phases run in order; frontend wiring for each screen happens alongside the backend work of the same phase, and the provider trial starts as soon as the SMS interface exists.

**Host approval slices**

- 4a, backend: built (decision 0012)
- 4b, guard screens: built
- 4c, the page a host opens from the SMS link (`/a/`): built

**Admin slices**

- 5a, admin sign-in, backend and screens: built (decision 0013)
- 5b-1, visitor register, visit detail, photos and CSV export: built, and its performance measured with 300,000 visits (decision 0014)
- 5b-2, dashboard, approval and override reports, audit screen and verification: built (decision 0015). The speed of the verification must be measured again on Azure
- 5c-1, hosts, backend and screens: built (decision 0016)
- 5c-2, guards and their devices, and the session check on every guard request, backend and screens: built (decision 0017)
- 5c-3, client settings, backend and screen: built (decision 0018). Not built: "override allowed", and audit retention with its nightly purge
- 5d, force-out by an admin, backend and screen: built (decision 0019)

**Look slices**

- L1, design tokens and the light and dark theme, frontend only: built (decision 0020)
- L2, the look of the guard screens, frontend only: built (decision 0021)
- L3, the look of the admin screens and the host's page, frontend only: built (decision 0022)
- L4, the dashboard charts: later
- L5, font files: later
- Polish slice, after L4: later

**Exit criteria**

- Phase 2: a visit can be registered with and without a host, approved, approved from a later time or rejected by the host, and checked out, with every step in the audit trail
- Phase 3: an admin can find any visit, see its timeline, export it, and verify the audit chain
- Phase 4: the end-to-end tests pass in QA and a database restore has been timed
- Phase 6: one full week at the pilot site with delivery rate and override rate reviewed daily

## Risks and open decisions

The biggest risks are an OTP that does not arrive at a busy gate and a part-time team running out of calendar time.

| Risk | Effect | Mitigation |
| --- | --- | --- |
| OTP not delivered at the gate | queue builds; guard bypasses the system | two providers with automatic fallback, resend after 30 seconds, delivery metrics, recorded override |
| Override used as a shortcut | OTP control becomes meaningless | reason and photo mandatory, override rate on the dashboard and alert, visible in audit |
| Weak mobile signal at factory gates | photo and visit uploads fail | retry queue with a visible banner; recommend a data plan or Wi-Fi at the gate; offline mode is a later module |
| DLT sender and template approval delays | pilot cannot start | submit in week 1 with both providers |
| Part-time founders | schedule slips | cut order if late: Hindi polish, CSV export, host directory UI (use seed data), dashboard chart |
| Consent and contract wording | legal exposure | lawyer review of consent text, data processing agreement and retention before the first paid client |
| Flat low pricing | each site loses money after SMS and support | price per site with a visit bundle; cap the free pilot |
| Prototype code quality | rework in the frontend | treat it as a UI reference; budget time to refactor as screens are wired |

**Decisions needed**

- [ ] Decided: OTP at check-in and check-out is a client setting; where OTP is required the guard can override with a reason, note and photo
- [ ] Primary SMS provider, decided after the one-week trial on MSG91 and Fast2SMS
- [ ] Decided: audit retention one year by default, client-adjustable up to three years; visit data 180 days
- [ ] Who supplies the gate device: the client, or Craquant
- [ ] Pricing: per site per month with an included visit bundle and a per-visit rate above it
- [ ] First pilot client, site, and expected visits per day
- [ ] Decided: Hindi is in the first release, with the product's `hi.js` rewritten in modern Hinglish
- [ ] Shared database with row-level security (recommended) or one database per tenant
