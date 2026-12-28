# 0017: Admin screens for guards and devices, and the session check

Date: 2026-12-29
Status: accepted

This is slice 5c-2. Client settings follow in 5c-3.
It partly replaces two earlier rules, whose files stay as they are:

- Only the owner role could add users or change more than their PIN and lockout (migration 0002, on which
  0013 builds). For guards that is over. For admins 0013 still holds. Tenants, sites and gates also stay
  with the owner role through `vp`, and client settings do until 5c-3.
- 0007 let an access token work for up to 15 minutes after a revoke, reset or disable. It no longer does.

## What the API role may write

**Decision:** Migration 0009 gives `visitorpass_app` narrow rights on `users`:

| Command | Allowed |
| --- | --- |
| INSERT | 9 columns: `id`, `tenant_id`, `site_id`, `role`, `user_code`, `name`, `mobile`, `pin_hash`, `must_change_pin` |
| UPDATE | 4 columns: `name`, `mobile`, `site_id`, `status`, besides the PIN and lockout columns of migration 0002 |
| DELETE | never; a guard is switched off |

Two restrictive policies check each row again, whatever another policy allows later. `users_app_insert`
takes only the own client and the role `guard`. `users_app_update` checks the client before and after the
change. The trigger `users_app_keeps_admins` stops the API role from changing the name, mobile, site or
status of an admin. It does not affect the owner role, and so not `vp`.
**Why:** A bug in the API must not make, change or switch off an admin. Grants and policies alone cannot
tell an admin's columns from a guard's, and admin sign-in must still write the lockout columns.
**Consequences:** Neither the API nor `vp` changes a user code, so a code always means the same person.
`shifts.ended_how` also allows `admin`. The way back to 0008 stops with a clear message, changing
nothing, if such a shift exists.

## Every guard request checks the session

**Decision:** Each guard request checks, in the same transaction as its action, that the guard and the
client are active and the session is live. A request that writes locks the guard's row first, so a
disable at the same moment either waits for it or is seen by it. A request that only reads takes no lock.
Otherwise the answer is 401 `session_ended`, and the guard app returns to the sign-in.
Signing out is exempt, so it is always safe to repeat.
**Consequences:** Disabling, a move, a PIN reset, a blocked phone and a suspended client count at once.

## What each change ends

| Change | Sessions | Open shift | Also |
| --- | --- | --- | --- |
| Switched off | end | ends | an unused backup code is cancelled |
| Moved to another site | end | ends, at the old site | |
| New mobile | stay | stays | an OTP sent to the old number stops working |
| PIN reset | end | stays until the next sign-in, as before | a lock is cleared |
| Phone blocked | those on the phone end | ends for guards signed in on it | the phone is blocked for every guard of the client |

An admin ends a shift with `ended_how = admin`. Switching a guard on again lets them sign in with the old
PIN, but brings back nothing that ended.

## Endpoints and questions

**Decision:** Under `/api/v1/admin`: `POST /users/search`, `GET /users/{id}`, `POST /users`,
`PATCH /users/{id}`, `POST /users/{id}/disable` and `/enable`, `POST /devices/{id}/revoke`, and
`GET /devices` with the new filters `user_id`, `site_id` and `revoked`. `reset-pin` and `backup-code`
stay. The search never lists an admin, and an admin's ID is unknown to the others: 404 `user_not_found`.
As for hosts (0016), admins see only the last 4 digits of a mobile, and a closed or foreign site is
refused with `site_not_found`.

| 409 | When | Goes on with |
| --- | --- | --- |
| `user_code_in_use` | adding; codes of admins and of guards who are off count too | another code |
| `guard_mobile_in_use` | adding, or a new mobile; names the other guard | `confirm_duplicate` |
| `last_active_guard` | switching off or moving the last active guard of a site | `confirm_last_guard` |

**Why:** The last two are questions, not refusals: guards may share a phone, and a site may close.

## Screens

**Decision:** One menu item, Guards, with the tabs Guards and Devices. It leads to the list, "Add guard",
one guard, and the devices with "Block phone". A temporary PIN or backup code is shown once, kept in
memory only and gone when the admin leaves the page.
If a change raises both questions, they come one after the other, the last guard first, and the last
request carries both flags. "Save changes" also saves a new mobile that was typed; "Replace number" saves
only the number. The admin screens stay in English only.

## Audit

**Decision:** `user.created`, `user.updated`, `user.disabled`, `user.enabled`, `shift.ended` and
`device.revoked`, with the admin as actor. `user.updated` is one event per changed field. It names the
field only; for the site it also holds the old and new ID. The trail holds no name, mobile, PIN or code.

## Tests

810 backend tests (62 new) and 464 frontend tests (64 new), 1,274 in all. The backend tests run against a
real PostgreSQL and cover the grants, policies, trigger and way back of migration 0009, every guard
endpoint with an ended session, and a disable at the same moment as a check-in, shift start or refresh.

## Known gaps and open items

- Two admins who switch off the last two guards of a site at the same moment may both get no warning.
- Adding a guard takes no `Idempotency-Key`. If the reply is lost, trying again says that the code is in
  use. The guard is in the list, and "Reset PIN" gives a new PIN.
- A blocked phone gets a new ID when the app's data is cleared (0007). The PIN and OTP remain the barrier.
- Phones have no name; the list shows the first part of their ID.
- "Within 1 hour" for a backup code is fixed text and does not follow `BACKUP_CODE_TTL_MINUTES`.
- The cost of the two extra reads in every guard request is not measured.
- Migration 0009 has run only on scratch databases and the development database.
- The Hindi texts for `user_code_in_use`, `guard_mobile_in_use` and `last_active_guard` are drafts and
  need a Hindi reader.
