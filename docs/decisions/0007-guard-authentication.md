# 0007: Guard authentication

Date: 2026-12-23
Status: accepted

## Tenant code lookup

**Decision:** At login there is a tenant code but no tenant yet, so row-level security would hide
every tenant. The function `tenant_id_for_code(text)` turns an active tenant's code into its ID and
returns nothing else. It is SECURITY DEFINER with a fixed `search_path`, revoked from PUBLIC, and
executable by `visitorpass_app` only. `app.db.resolve_tenant_code` is its one caller and the one
read outside `tenant_session`.

**Consequences:** Row-level security is forced on the owner too, so the function needs the policy
`tenants_owner_code_lookup`: `visitorpass_owner` may SELECT active tenants without a tenant
context. The app role gains nothing. All other owner access still needs the tenant setting.

Update: decision 0012 adds a second lookup outside tenant_session, by approval link.

## Token design

**Decision:** All tokens are HS256 JWTs signed with `JWT_SECRET`, so the tenant always comes from a
signed token. Pending (5 minutes): PIN accepted, good only for the OTP step. Access (15 minutes):
not checked against the database; with a temporary PIN it allows only change-pin and logout.
Refresh: stored as SHA-256, one `sessions` row each, rotated on every use, all in one family with a
fixed end 6 hours after sign-in. Presenting a token that is not the current one revokes the family,
audited as `auth.logout` with reason `refresh_reuse`.
**Retry grace:** if the token was rotated within the last 30 seconds and its successor was never
used, the successor is revoked and a new one issued, because a weak connection can lose the reply.
The window runs from the first rotation. The revoked successor counts as reuse if presented.

## Lockout, codes and devices

**Decision:** 5 wrong PINs or backup codes lock the account for 15 minutes; a completed sign-in or
an admin reset clears the count. OTPs and backup codes are stored as HMACs with `OTP_HMAC_KEY`.
Send limits count `otp_challenges` rows. When a limit is reached, login still returns a pending
token, so a backup code works. A completed sign-in ends the guard's other sessions and closes an
old shift as `expired`. A PIN reset ends all of the guard's sessions.
**Devices:** one row per guard and device, but a revoke blocks the device ID for the whole tenant,
since guards share gate phones. The app generates the ID, so a reinstalled app gets a new one; the
PIN and OTP remain the real barrier.
**Failures:** services return a `Refusal` and the route raises it after the commit, so counters and
audit rows of failed attempts persist.

## Accepted limits

- An access token keeps working for up to 15 minutes after a logout, revoke, reset or disable.
- There is no per-IP login limit yet. Someone who knows a tenant code can add failed-login audit
  rows, and with a user code can lock that guard out.
- `account_locked` reveals that a user code exists.
- Expired `otp_challenges` (which hold mobiles), `sessions` and `backup_codes` rows need a cleanup
  job. It is deferred to the security slice.
- OTP send limits are counted per tenant, because row-level security hides other tenants' rows.
- The console SMS sender prints OTPs, so settings refuse it unless `APP_ENV=local`.
