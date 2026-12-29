# 0019: Force-out by an admin

Date: 2026-12-29
Status: accepted

This is slice 5d, the small step that 0014 left for later. Guards could already force a visitor out (0011).
Now an admin can too, from the visit's page. The rules for guards do not change.

## Endpoint

**Decision:** `POST /api/v1/admin/visits/{id}/force-out` closes an open visit. There is no undo.

| Part | Rule |
| --- | --- |
| `reason_code` | the same four as for guards: `left_unseen`, `otp_not_possible`, `duplicate_entry`, `other` |
| `note` | always required; at most 500 characters after spaces at both ends are removed; line breaks are allowed, other control characters are not |
| `Idempotency-Key` header | required; the admin screen keeps it in memory only |

| Answer | When |
| --- | --- |
| 422 `note_required` | the note is missing or blank |
| 422 `validation_error` | the note is too long or has bad characters, the reason is unknown, or the key is missing |
| 404 `visit_not_found` | no such visit, or it belongs to another client |
| 409 `visit_not_open` | the visit is already closed |
| 409 `idempotency_key_reused` | the key was sent before with another visit, reason or note |
| 409 `idempotency_key_expired` | the key was first sent more than 24 hours ago |

**Why the note is always required:** The admin was not at the gate, so the reason alone says too little. For
guards the note stays optional, except for `other`.

## What is stored

**Decision:** The visit becomes `checked_out` with the method `force_out`, the time of the request, the admin,
the reason and the note. The exit gate and shift stay empty, which 0011 already allows, so there is no
migration.

**No check-out time from the admin:** The app treats the leaving time of a forced-out visit as unknown, and
shows no time inside for it. If the admin knows more, the note says so, for example "left about 6 pm".

**Any site:** An admin may close visits at every site of the client, also one that is switched off.
Otherwise a visit left open there could never be closed.

## Only one request closes the visit

**Decision:** Guards and admins close a visit through the same conditional update: only if it is still open.
If an admin and a guard close it at the same moment, one wins and the other gets `visit_not_open`.
The admin's own user row is locked first. So the same key sent twice at once runs one after the other, and
the second request gets the first reply.

## What follows

- The visitor leaves the guards' on-site list and can check in again.
- The approval link stops working. A pending request leaves the guard's waiting list and the dashboard at
  once. The request itself is not changed and runs out to `expired`.
- "Forced out" stays one filter in the register and one number on the dashboard, for guards and admins.
- The register marks a visit that an admin closed with "by admin". The visit's page names the admin under
  "Closed by admin"; "Guard" is for guards only.
- The CSV has a new last column, "Closed by admin", with the admin's name. "Exit guard" stays empty then.

## Screen

**Decision:** An open visit has a "Force out" button on its page. The form names the visitor and the check-in
time, and warns that there is no undo and that a visitor who is really still inside is no longer on the
guards' list. Cancel keeps what was typed while the page stays open.

A retry after a lost reply or a server fault uses the same key. A refusal, or another reason or note, makes a
new one. After a force-out the visit is loaded again, and the register loads its list again from the first
page, with the same filters. The visit is also loaded again after `visit_not_open` and the two key errors,
because it may be closed by then.

## Audit

**Decision:** One `visit.force_out` event, as for guards, with the admin as actor and the visit's site. The
payload holds only `status_from`, `status_to`, `check_out_method` and `reason_code`. It has no note, name,
mobile, gate or shift.

## Tests

The backend tests run against a real PostgreSQL. They cover every refusal, a switched-off site, the same key
sent twice at the same moment, an admin against a guard at the same moment in both orders, and what the
lists, the dashboard, the CSV, the approval link, the audit trail and the logs show afterwards. The frontend
tests cover the form, the keys, every error and the "by admin" mark, against a fake API.

## Known gaps and open items

- The admin's session is checked just before the action, in a transaction of its own, as for the other admin
  changes. An admin who is switched off at that same instant can still close the visit.
- A note can hold personal data. A database error can put it in PostgreSQL's own server log.
- The register list now looks up who closed each visit. Its speed with that is not measured.
- A pending approval of a closed visit still shows as "Waiting" on the admin screens until it expires.
- A visitor who is really still inside drops off the guards' list. The form warns, but nothing prevents it.
- Loading the visit again adds one more `visit.viewed` event for each force-out.
- The CSV has one more column at the end. Anything that reads it by position must be checked.
- The Hindi text for `note_required` is a draft and needs a Hindi reader.
- The wording of the two key errors for the admin screen is in English only, like the admin screens.
