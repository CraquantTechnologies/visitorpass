# 0011: Check-out and the already-inside rule

Date: 2026-12-25
Status: accepted

## One open visit per person and site

**Decision:** A visitor who is inside a site cannot be checked in there again until that visit is
closed, by a check-out or by a force-out with a reason. `POST /visits` answers 409
`already_checked_in` with the visit's ID, time and entry gate. The rule is per site: the same person
may be inside two sites of one client, and a guard sees and closes visits at their own site only.
**Who counts as the same person:** the same profile, or the same mobile and name, ignoring capitals.
Other people may share the mobile (0009), so the lookup shows who on it is already inside.
**How:** a unique index on (`tenant_id`, `site_id`, `visitor_id`) where the status is `checked_in`.
Check-in and check-out also take a lock on tenant, site and mobile, because two guards adding one
new person at once would make two profiles, which the index allows. If the index refuses a visit the
guard still gets the 409. A replay with the same `Idempotency-Key` still returns the first visit.
**Consequences:** Entering a visitor again after a lost key (a limit in 0010) no longer makes a
second visit at that site. A guard who types another name for the same person can still get round
the rule; the names shown in the picker make that visible.

## Check-out

**Decision:** The guard types the mobile, sees a card and confirms. Any gate of the site will do;
the visit keeps its entry gate and also stores the exit gate and shift. OTP at check-out reuses
0009 with its own purpose, so its tokens and send limits are separate from check-in, and no OTP is
sent to someone who is not inside. An override also needs a new photo, covered by the consent given
at entry (to be confirmed by the lawyer with the notice wording).
**Force-out:** never needs an OTP and always needs a reason: `left_unseen`, `otp_not_possible`,
`duplicate_entry` or `other`, which also needs a note.
**Removed country codes:** the typed number is compared with the open visits, not with the allowed
codes, so a visitor whose code was removed can still leave. Without a +, the client's own codes win;
if two visitors' numbers still fit, the guard must type the + (`country_code_needed`).

## What the guard may see

**Decision:** For open visits at their own site, a guard may see the entry photo on the card
(`GET /visits/{id}/photo`, each view audited as `photo.viewed`) and the company, on the card and in
the on-site list, without a verified OTP. The mobile is never returned.
**Why:** Comparing the face is the point of the card, and the gate itself typed the company. Signed
links can replace the photo endpoint when Blob storage arrives.

## Migration 0004 and existing duplicates

**Decision:** 0004 counts people with more than one open visit at a site. If there are any it stops
with the numbers and changes nothing; it never closes a visit by itself. Row-level security is lifted
from the owner for the count, inside the migration's transaction, or the count would always be 0.
On a development database, the superuser closes all but the newest one first:

```sql
BEGIN;
WITH ranked AS (
  SELECT id, row_number() OVER (
           PARTITION BY tenant_id, site_id, visitor_id ORDER BY check_in_at DESC, id) AS n
  FROM visits WHERE status = 'checked_in')
UPDATE visits v
SET status = 'checked_out', check_out_at = now(),
    check_out_method = 'force_out', force_out_reason = 'duplicate_entry'
FROM ranked r WHERE r.id = v.id AND r.n > 1;
-- Check the count, then COMMIT; or ROLLBACK;
```

It writes no audit events, so it is not for a client's data.

## Open item and accepted limits

- **Open:** if a client ever needs check-out at any of its sites, that becomes a client setting.
- Exit gate and shift can be empty in the database: visits closed by the SQL above have none, and an
  admin's force-out (step 5) has no shift. The API always fills them for a guard.
- Downgrading 0004 deletes the check-out OTPs and the exit gate, shift, note, override and photo path.
