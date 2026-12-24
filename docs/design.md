# VisitorPass Phase 1: development design

Dec 16, 2026 @Ashish

## Scope and goals

Phase 1 is a guard-operated digital visitor register for factories and offices, built on the prototype's screens with most feature flags switched off. It is one codebase, multi-tenant from day one, so adding modules later is configuration and new screens, not a rewrite.

**Goals**

- A guard registers any visitor in about a minute: mobile, OTP, name, purpose, optional host, photo.
- OTP at check-in and at check-out is a client setting, off by default for a new client. Check-out is a lookup by mobile number with a confirm card.
- Host is optional. Approval is optional: the guard approves himself and records how (phone call, in person), or sends the host an SMS link. The host can approve now, approve from a later time, or reject.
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

**Sizing assumptions (to confirm with the first client)**

| Item | Assumption |
| --- | --- |
| Pilot sites | 1 to 5 |
| Visits per site per day | up to 300 |
| Photo | one per visit, compressed to about 100 KB |
| Retention | Visits 180 days, then purged. Audit trail one year by default, client-adjustable up to three years. |

## Architecture and stack

One FastAPI service holds all business rules. The guard app, admin console and host approval page are three front ends of the same React build, and every external service sits behind the API.

*Diagram: One API serves three front doors; data and SMS sit behind it (architecture · 3 front doors, 1 API, 4 services)*

All three front doors call the same API with a signed token; the host page uses a single-use link token instead. Photos and keys never reach the browser directly.

**Stack**

- Backend: Python, FastAPI, Pydantic, SQLAlchemy with Alembic migrations
- Database: PostgreSQL with row-level security
- Frontend: React 18 and Vite, installable as a web app (PWA)
- Auth: JWT access tokens with refresh rotation; PIN hashed with argon2
- Scheduled work: nightly retention purge and audit-chain verification, as a Container Apps job
- Hosting: Azure India region (Container Apps, Static Web Apps, PostgreSQL Flexible Server, Blob Storage, Key Vault)

Later modules (QR scan, kiosk, SOS, blacklist, outbox) are added as new routers and screens behind the same API and the same feature flags, so Phase 1 data and screens do not change.

## Multi-tenancy and data model

Every table carries `tenant_id`. Isolation is enforced twice: the API sets the tenant from the signed token on every request, and PostgreSQL row-level security rejects any row from another tenant even if the application code has a bug.

| Table | Holds | Notes |
| --- | --- | --- |
| `tenants` | client company, sign-in code, plan, retention days, OTP policy, allowed country codes, guard session length, feature flags | settings in one JSON column, changed only by the owner role; flags default off. Built so far: `otp_at_check_in`, `otp_at_check_out`, `allowed_country_codes` |
| `sites`, `gates` | factory or office, and its gates | a tenant has one or more sites |
| `users` | guards and admins: role, name, site, registered mobile, PIN hash, active | PIN hashed with argon2; lockout after 5 wrong tries |
| `hosts` | name, mobile, email, department, active | optional on a visit |
| `visitors` | visitor profiles: one or more per tenant and mobile, each with name, company, last visit | not unique on (`tenant_id`, `mobile`): several people can share a mobile, and the guard picks a profile or adds a new person |
| `visits` | the core record, see below | one row per entry |
| `otp_challenges` | purpose (guard sign-in, visitor check-in or visitor check-out), mobile, HMAC of the code, expiry, attempts, verified time, override reason and note, used time | 5-minute expiry, 3 attempts, code never stored in clear |
| `sms_log` | template, provider, provider message ID, delivery status | drives billing and the delivery report |
| `audit_events` | append-only event trail | see Audit trail |

Also stored: `shifts` (guard, gate, start, end, how it ended), `guard_devices` (device, last seen, revoked), `backup_codes` (hashed, single use, expiring), `photo_uploads` (guard, storage path, size, expiry, used time) and `idempotency_keys` (guard, key, request hash, response, expiry). Changes to OTP policy are recorded in the audit trail. Every tenant-owned table, including these, has row-level security.

**`visits` columns**

- Who and where: `visitor_id`, `visitor_name` and `visitor_company` (a snapshot stored on the visit, so history is never overwritten), `site_id`, `gate_id`, `shift_id`, `visitor_type` (`visitor`, `vendor`, `contractor`, `delivery`, `interview` or `other`; checked by the app, not the database), `purpose`, `host_id` (nullable)
- Status: `pending_approval`, `approved`, `checked_in`, `checked_out`, `rejected`, `cancelled`, `expired` (transitions are in the table below; only `checked_in` counts as on site)
- Approval: `approval_method` (`none`, `guard_phone`, `guard_in_person`, `guard_other`, `host_link`), `approved_by`, `approved_at`, `approval_note`, `not_before` (set when the host approves from a later time), `approval_expires_at`. Only `approval_method` exists so far; the others come with the approval step
- Verification: `otp_status_in` and `otp_status_out`, each one of `verified`, `overridden`, `failed`, `not_required`; `otp_verified_at`, `otp_override_reason`, `otp_override_note` for the entry, and `otp_out_verified_at`, `otp_out_override_reason`, `otp_out_override_note` for the exit
- Evidence: `photo_path` in blob storage, `photo_out_path` (only after an override at check-out), `id_type` and `id_last4` (both nullable), `consent_version`, `consent_at`
- Movement: `check_in_at`, `check_out_at`, `check_out_by`, `check_out_gate_id`, `check_out_shift_id`, `check_out_method` (`mobile_lookup`, `force_out`), `force_out_reason` (`left_unseen`, `otp_not_possible`, `duplicate_entry`, `other`), `force_out_note` (required for `other`)

**Indexes**

- (`tenant_id`, `check_in_at` descending) for the register
- a partial index on `status = 'checked_in'` for the on-site list
- a unique partial index on (`tenant_id`, `site_id`, `visitor_id`) where `status = 'checked_in'`: one open visit per visitor and site (decision 0011)
- (`tenant_id`, `mobile`) on `visitors` for check-out lookup

**Privacy choices**

- Mobile is stored as given because check-out lookup and SMS need it; the API never returns it to a guard.
- Full ID numbers are never stored. Photos are stored privately in blob storage and served through short-lived signed links.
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
- The visit stores `otp_override_reason`. The admin dashboard shows overrides per site per day, and the audit trail records `otp.override`.
- The mobile number is still required, because check-out is a lookup by mobile.

**After verification**

1. The guard enters name, company, visitor type and purpose, an optional host and optional ID (type and last 4 characters), and takes the photo (uploaded first and referenced by a token). The visitor accepts the consent text before the photo.
2. Approval has three paths: none needed; the guard approves and records the method (phone, in person, other) and a note; or the guard sends the host an SMS link and the visit waits as `pending_approval`. The guard can resend the link while the request is pending. On the link the host can approve now, approve from a later time (for example in 30 minutes or 1 hour), or reject. A later-time approval makes the visit `approved` with a not-before time; the guard checks the visitor in once that time arrives, or earlier with a recorded note, and can cancel the visit. The system does not tell the visitor; the guard does.
3. The visit becomes `checked_in` and the guard's screen shows the pass summary (visit ID, name, host, time). Only `checked_in` counts as on site. A QR or printed pass is a later module.
4. If the host rejects, the visit becomes `rejected` and the guard sees it on the pending list. A host request with no answer becomes `expired` after the time the client sets.
5. At the exit the guard types the visitor's mobile and sees a confirm card: photo, name, company, host and check-in time. If several people with that mobile are inside, the guard picks one. Any gate of the site will do; the exit gate and shift are stored. Where the client requires OTP at check-out, the visitor enters an OTP first; an override also needs a new photo. The visit becomes `checked_out` through a conditional update, so a second check-out of the same visit fails. If a visitor left unseen or cannot receive the OTP, a guard or an admin can force the visit out, always with a reason.
6. A visitor who is inside a site cannot be checked in there again until that visit is closed. They may be inside two sites of one client, and a guard sees and closes visits at their own site only. See decision 0011.

| Status | Meaning | Next |
| --- | --- | --- |
| `pending_approval` | waiting for the host's decision | `checked_in`, `approved`, `rejected`, `cancelled`, `expired` |
| `approved` | host approved from a later time; waiting for the not-before time | `checked_in`, `cancelled`, `expired` |
| `checked_in` | inside the site | `checked_out` |
| `checked_out` | has left | none |
| `rejected` | host declined | none |
| `cancelled` | cancelled by a guard or an admin | none |
| `expired` | no host answer, or an approval never used, within the client’s expiry | none |

A host decision that arrives after a visit is rejected, cancelled or expired is ignored and logged. Every transition is a conditional update, and each gate action takes an `Idempotency-Key`, so a retry on a weak connection never repeats it.

## Audit trail

The audit trail is a Phase 1 feature because it is what lets a client check every action at the gate. It is append-only and tamper-evident: any edited row, broken link or gap shows up when the chain is verified, and deletion of the newest events is caught by the daily anchoring below. See decision 0006.

**Design**

- One row per event in `audit_events`: time, tenant, a per-tenant sequence number, site, actor type and ID (empty for a system actor), action, the record it touches, the previous hash and its own hash, and a JSON `payload` field of ids and codes only; for a settings change it holds the setting name and its old and new value. Device and IP are not stored.
- Actor types are `guard`, `admin`, `host_link` (a host acting from an SMS link) and `system`.
- The application's database role has INSERT and SELECT only on this table, and a trigger rejects UPDATE and DELETE. Only the retention job, running as a separate role, may delete rows past their retention date.
- Each row stores `prev_hash` and `hash` (SHA-256 over the previous hash and the row's canonical content), chained per tenant. A nightly job and an admin "verify" button recompute the chain and report the first broken row.
- Events store ids and codes only, never mobile numbers, names, free-text notes, photos or ID characters, so the audit trail can be kept longer than the visit records. The retention period for audit rows is a tenant setting; the default is one year, and a client can set up to three years.
- Events are written in the same database transaction as the change they describe, so an action cannot succeed without its trail.
- Anchoring: a daily copy of each tenant’s chain head is written to write-once storage outside the main database, so a rewritten chain no longer matches. When the purge job deletes old rows it stores a checkpoint hash, and verification starts from that checkpoint. Audit payloads hold no personal data.
- Changes to OTP policy and other settings are audited with the old and new values and take effect immediately for every visit, including visitors already inside.

**Events recorded**

| Group | Actions |
| --- | --- |
| Sign-in | `auth.login`, `auth.login_failed`, `auth.lockout`, `auth.logout` |
| OTP | `otp.sent`, `otp.verified`, `otp.failed`, `otp.override` (with reason) |
| Visit | `visit.created`, `visit.checked_in`, `visit.checked_out`, `visit.force_out` |
| Approval | `approval.recorded_by_guard` (method), `approval.link_sent`, `approval.approved_by_host`, `approval.rejected_by_host` |
| Admin data | `host.created`, `host.updated`, `host.disabled`, `user.created`, `user.disabled`, `settings.changed` |
| Data handling | `export.csv` (who and row count), `photo.viewed`, `purge.run` (counts), `audit.verified` |

Added events: `shift.started`, `shift.ended` (with how it ended), `approval.link_resent`, `approval.approved_for_later`, `visit.cancelled`, `visit.expired`, `auth.backup_code_issued`, `auth.pin_reset`, `auth.pin_changed`, `device.revoked`, `tenant.created`, `site.created`, `gate.created`. `settings.changed` carries the old and new value of every OTP setting.

**Admin screen**

Filter by date range, actor, action and visit ID; open a visit to see its full timeline; export the filtered rows to CSV. Viewing photos and exporting are themselves audited.

## API list

A FastAPI service under `/api/v1`. The tenant and role always come from the signed token, never from the request body. FastAPI generates the OpenAPI spec, which the frontend and any client integration use as the contract.

| Area | Method and path | Who | Purpose |
| --- | --- | --- | --- |
| Auth | `POST /auth/login` | guard, admin | user code + PIN + device ID, then an OTP step for guards; returns short-lived access token and refresh token |
| Auth | `POST /auth/refresh`, `POST /auth/logout` | any | rotate or revoke the session |
| OTP | `POST /otp/send` | guard | send OTP to a mobile; rate limited. All three OTP calls take a `purpose`, `check_in` (default) or `check_out`; for check-out the visitor must be inside |
| OTP | `POST /otp/verify` | guard | check code; returns a 15-minute `otp_token` bound to that mobile |
| OTP | `POST /otp/override` | guard | reason code + note; returns an `otp_token` flagged as overridden |
| Visitor | `POST /visitors/lookup` | guard | profiles for a mobile. Where OTP is required it needs a valid `otp_token`, and company is shown only after a verified OTP, not after an override. Names only where OTP is off. Each profile says whether that person is already inside this site, since when and at which gate. The mobile is in the body because access logs print URLs |
| Visit | `POST /photos` | guard | upload the compressed JPEG (500 KB at most); returns a token for one visit, valid 1 hour |
| Visit | `POST /visits` | guard | create the visit from the photo token, the `otp_token` where required, and the form; needs an open shift; 409 `already_checked_in` if the visitor is inside this site; returns `checked_in` or, once approval is built, `pending_approval` |
| Approval | `POST /visits/{id}/approve` | guard | record method (`guard_phone`, `guard_in_person`, `guard_other`) and note |
| Approval | `POST /visits/{id}/send-approval-link` | guard | SMS the host a single-use link |
| Approval | `POST /visits/{id}/check-in` | guard | complete entry after approval |
| Gate | `GET /visits/on-site` | guard, admin | everyone currently inside; for a guard, at their own site. Name, company, type, entry gate and time, never the mobile. Cursor pages. The admin's part comes with admin sign-in |
| Check-out | `POST /checkout/lookup` | guard | the confirm cards of a mobile's open visits at the guard's site; needs an `otp_token` where OTP at check-out is on |
| Check-out | `GET /visits/{id}/photo` | guard | the entry photo for the card; open visits at the guard's own site only (audited) |
| Check-out | `POST /visits/{id}/check-out` | guard | close the visit, with the visitor's mobile, the `otp_token` where required, and a new photo after an override; needs an open shift |
| Check-out | `POST /visits/{id}/force-out` | guard, admin | close with a reason code, and a note for `other`; no OTP. The admin's part comes with admin sign-in |
| Host link | `GET /a/{token}`, `POST /a/{token}/decision` | host (no login) | view the request, approve or reject with a note; single use, expires |
| Admin | `GET /admin/dashboard` | admin | counts and hourly chart |
| Admin | `GET /admin/visits`, `GET /admin/visits/export.csv`, `GET /admin/visits/{id}` | admin | register, filters, export, detail with timeline |
| Admin | `GET /admin/visits/{id}/photo` | admin | short-lived signed photo link (audited) |
| Admin | `/admin/hosts`, `/admin/users`, `/admin/settings` | admin | create, read, update, disable |
| Admin | `GET /admin/audit`, `GET /admin/audit/export.csv`, `POST /admin/audit/verify` | admin | search, export, verify the chain |
| Ops | `GET /healthz`, `POST /webhooks/sms/{provider}` | system | health check and delivery receipts |

**Changes after the architecture review**

- Guard sign-in adds an OTP step (`POST /auth/otp/send`, `POST /auth/otp/verify`), or a one-time backup code issued by an admin (`POST /admin/users/{id}/backup-code`); `POST /admin/users/{id}/reset-pin` resets a PIN.
- `POST /shifts/start` (picks the gate) and `POST /shifts/end`; every visit stores its shift.
- `GET /gates` returns the ID and name of the active gates at the signed-in guard's own site, the same gates `POST /shifts/start` accepts. The list is short, so it has no pagination. `GET /me` returns the guard's name and open shift (gate and start time), or no shift. Both are for guards only, read-only and not audited.
- `POST /photos` uploads the photo first and returns a token that `POST /visits` references. Unused uploads are deleted by a cleanup job.
- `POST /visitors/lookup` returns the profiles for a mobile; `POST /visits` takes a profile ID or a new person. Without an ID, the same mobile and name reuses the profile.
- `POST /visits/{id}/resend-link` and `POST /visits/{id}/cancel`.
- The host decision accepts `approve_from` (a later time) as well as approve and reject.
- `GET /admin/reports/approvals` (per guard and per host, filterable by date and site) and `GET /admin/reports/overrides`; `GET /admin/devices` and `POST /admin/devices/{id}/revoke` list devices and revoke one for the whole tenant.
- `POST /auth/change-pin` replaces a temporary PIN. See decision 0007 for guard sign-in.
- OTP at check-out applies when the client policy requires it. Every status change is a conditional update.

**Who may do what**

| Action | Guard | Admin | Host link | System |
| --- | --- | --- | --- | --- |
| Register a visit, check in, check out | yes | no | no | no |
| Approve with a method and note; send or resend the link | yes | no | no | no |
| Approve now, approve from a later time, or reject | no | no | yes | no |
| Cancel a visit | yes | yes | no | no |
| Force a visit out, with a reason | yes | yes | no | no |
| OTP override, where OTP is required | yes | no | no | no |
| Start and end a shift | yes | no | no | no |
| Register, reports, audit log, exports, settings | no | yes | no | no |
| Hosts, guards, backup codes, PIN resets, devices | no | yes | no | no |
| View a photo (audited) | open visits at own site only | yes | no | no |
| Purge, chain verification and anchoring, expire stale requests | no | no | no | yes |

**Conventions**

- `POST /visits`, check-out and force-out take an `Idempotency-Key` header, so a retry on a weak connection never repeats them. The same key with another body is refused with 409.
- Mobiles are normalised to E.164 on input (for example +919876543210). A number typed without a country code takes the first of the client's allowed codes; a code that is not allowed is refused. Errors use one JSON problem format with a stable `code` the frontend translates.
- Lists use cursor pagination. Rate limits apply per mobile, per device and per tenant, tightest on `/otp/send`.
- Host links carry a random 128-bit token, are stored hashed, work once, and expire after 2 hours (setting).

## SMS provider interface and fallback

The application never calls a provider directly. It calls one interface, so MSG91 and Fast2SMS (the two to trial) are interchangeable by configuration, and a failing provider cannot stop the gate.

```python
class SmsProvider(Protocol):
    name: str
    async def send(self, to: str, template: str, params: dict) -> SendResult: ...
    def parse_receipt(self, payload: dict) -> DeliveryReceipt: ...
```

**Routing rules**

- Each tenant has a primary and a fallback provider in settings. Credentials sit in Azure Key Vault, never in the database or the repository.
- If the primary returns an error or takes longer than 5 seconds, the same OTP is sent immediately through the fallback.
- If no delivery receipt arrives within 30 seconds, the guard's screen enables **Resend**. A resend goes through the other provider. A challenge allows at most 3 sends. This is for visitor OTPs; guard sign-in has no resend button (decision 0008).
- A circuit breaker marks a provider down for 5 minutes after 5 consecutive failures, so the gate does not wait on a dead route.
- Delivery receipts arrive at `POST /webhooks/sms/{provider}` and update `sms_log`.

**Templates**

Two DLT-registered templates, both English: `otp_entry` and `approval_request` (with the host link). Hindi text is not used in SMS because it splits into 70-character messages and costs more. Register the sender ID and templates with both providers before the first pilot, since approval can take a day or two.

**What the one-week provider trial measures**

The admin report shows, per provider and per operator (Jio, Airtel, Vi): messages sent, delivered percentage, median and 95th-percentile delivery time. Pick the primary on those numbers from real gate locations, not on price.

**Cost tracking**

`sms_log` counts messages per tenant per month. This feeds the visit bundle in pricing and a monthly usage statement for each client.

## Security, privacy and DPDP

The client is the data fiduciary and Craquant is its processor. The contract should say so, and the product should make the client's obligations easy to meet.

**Application security**

- Guard sign-in is user code plus PIN plus an OTP to the guard’s registered mobile, bound to a device ID, with lockout after 5 wrong attempts. The prototype's bare 4-digit PIN is not enough on its own.
- Short-lived access tokens with refresh rotation; a guard can be disabled by an admin and the session ends at the next refresh.
- Input validation on every endpoint (Pydantic), parameterised queries only, and rate limits on OTP, login and host-link endpoints.
- HTTPS only, HSTS, strict CORS to the app's own origin, and security headers on the frontend.
- Photos are uploaded through the API, stored in a private container, and read only through signed links that expire in minutes.
- Secrets in Key Vault; database and blob storage encrypted at rest by Azure; backups encrypted.
- Admin sign-in is a password plus an authenticator code. Guard sessions last 6 hours (one setting for all clients for now; per client later) and end at sign-out. An admin can revoke a guard’s device or issue a backup code.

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
| Walk-in form | Order: mobile, OTP (when required), profile pick or new person, consent and photo, details, approval choice (with the approval step). ID fields optional (type and last 4). The host picker comes with step 4 or 5 (decision 0010). Approval choice: no host, guard approves with a method and note, or send host link, with resend while pending |
| OTP override | Only where OTP is required: after two sends or 60 seconds, show Override with reason codes and a note; photo becomes mandatory |
| Check-out | New screen: type mobile, see the confirm card, pick the visit if several are open; an OTP step where the client requires it. Force out with a reason is available to guards and admins |
| Host approval | Public route `/a/:token`, no login, mobile-first, one decision per link |
| On-site list and approvals | Refresh every 30 seconds while open, with a refresh button; filter by name only, no search by visit ID; no websockets in Phase 1 |
| Admin audit | Extend the existing screen: filters, visit timeline, CSV export, integrity verify |
| Settings | OTP at check-in and check-out, override allowed, guard session length, approval expiry, retention days, language, grievance email, override reasons. SMS provider and keys are internal to Craquant, not tenant-editable |
| Language | English and Hindi switch; rewrite `hi.js` in modern Hinglish (the wording in the screen reference); API error codes map to translation keys |
| Photo capture | Camera through the browser, compress on the device to about 100 KB, retry on weak network with a visible queue banner |
| Delivery as an app | Installable web app (PWA) on the guard's Android phone or tablet; no native app in Phase 1 |
| Tests | Playwright end-to-end tests for the normal visit, host-link approval, OTP override and check-out by mobile |

New screens after the review: shift start (pick a gate) and end, profile picker, host approval with a wait time, approval and override reports, guard device list, backup code and PIN reset.

**Guard screens (built in slices 2b and 3b, under `/guard`)**

| Screen | What it does |
| --- | --- |
| Sign-in | Company code (remembered on the device after a successful sign-in), user code, and PIN on a large on-screen pad. Needs a connection |
| One-time code | The 6-digit OTP, or a backup code. Opens on the backup code when no OTP could be sent. No resend: Back and the PIN send a new OTP |
| Change PIN | Only with a temporary PIN: the current PIN, then the new one twice. Only this and sign-out are possible |
| Pick a gate | The gates from `GET /gates`; tapping one starts the shift. Skipped when a shift is already open |
| Home | "New visitor", guard, gate, shift start, and "End shift and sign out" |
| Visitor's mobile | One number; the lookup then decides what comes next |
| Visitor's OTP | Only when the server asks for it. The 6-digit OTP, "Send code again", and "Continue without OTP" (reason and note) once the override is open |
| Who is it? | The profiles stored for the mobile, or a new person. Skipped when there are none |
| Visitor's photo | The notice and its tick box, then the phone's camera, a preview and "Take again" |
| Visitor's details | Name, company, visitor type, purpose, optional ID type and last 4 characters, and "Check in" |
| Visitor pass | "Checked in", name, photo, gate and time, then "Next visitor" |

An English and हिन्दी switch is on every screen and is remembered on the device. While the app asks the server where the guard is up to, it shows a short loading screen with a retry button if that fails. Session handling is in decision 0008, and visitor entry in decision 0010.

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

**Exit criteria**

- Phase 2: a visit can be registered, approved by each of the three paths, and checked out, with every step in the audit trail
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
