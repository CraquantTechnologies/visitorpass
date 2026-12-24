# 0009: Visitor entry

Date: 2026-12-24
Status: accepted

## The split

**Decision:** The gate workflow is built in three slices. 3a is the entry backend: visitor OTP,
override, lookup, photo upload and `POST /visits`. 3b is the guard's entry screens and camera. 3c
is the on-site list, check-out and force-out. In 3a every visit is created as `checked_in` with
approval `none`. The other approval columns come with step 4 (approval).

## Visitor OTP and override

**Decision:** Visitor OTPs share `otp_challenges` with guard sign-in, under their own `purpose` and
their own send limits (5 per mobile and 60 per device an hour), so a busy gate cannot block guard
sign-in. The device comes from the guard's session. Verify and override return a 15-minute signed
token that holds the challenge ID, never the mobile. It is good for one visit, by that guard, for
that mobile, so two people sharing a mobile need two OTPs.
**Override:** open after two sends, or 60 seconds after the first, counted for the mobile and device
over the last hour and since the last finished OTP, so an earlier visit never opens it. A send
counts even if the SMS provider failed, so an SMS outage cannot block the gate.
**Policy:** read inside each action's transaction and never cached. With OTP off, a visit records
`not_required` and ignores any token, and an override is refused.

## Photos

**Decision:** `POST /photos` stores the photo first and returns a token, so a weak connection
retries a small step and not the whole entry. The token works once, for the guard who uploaded it,
for 1 hour. Every visit needs a photo. The API stops reading at 500 KB (512,000 bytes) plus the form
headers. Storage is behind `app/providers/photos.py`; the local-disk store is refused unless
`APP_ENV=local`. File names hold IDs only. `python-multipart` was added to read the upload.

**Consequences:** The server checks the content type and the first and last bytes. It does not
decode or re-encode the photo, so the 3b camera code must re-encode it on the phone, which removes
location data.

## Idempotency

**Decision:** `POST /visits` needs an `Idempotency-Key`. Under the guard's row lock the key is looked
up before anything else, since a retry finds its photo and OTP token already used. The same body gets
the stored response; another body gets 409. Only successes are stored, so a refused entry can be
corrected and sent again with the same key. The body is stored as a keyed hash and the response holds
IDs, codes and times only. After 24 hours the key gets 409, never a second visit.

## Mobile numbers and country codes

**Decision:** `app/mobile.py` is the only place that knows a country code. It returns E.164. Each
client has `allowed_country_codes` (default `+91`); a number typed without a code takes the first.
Indian numbers are 10 digits starting 6 to 9, and may be typed with a leading 0 or 91. For any other
code the total is 8 to 15 digits, and a number that includes its code needs the +.
Settings are in `tenants.settings`, which only the owner role can change. The audit trail records
codes without the plus, as `91.971`, so the payload rules did not change.

## Accepted limits

- With OTP off, a guard can look up the names stored for any mobile. Lookups are not audited. A
  per-device limit on these lookups goes to the security step (step 7).
- A JPEG with extra data after its end marker (some motion photos) is refused. Re-encoding in 3b
  avoids this.
- A country code that is removed blocks new entries at once. Check-out (3c) must still find visitors
  already inside whose number has that code.
- Visitor types are checked by the app only, not by a database constraint.
- Expired OTPs (which hold mobiles and override notes), unused photos and old idempotency keys stay
  until the cleanup job in the security slice.
- Downgrading migration 0003 deletes all visit data, and stops if a user has a non-Indian mobile.
