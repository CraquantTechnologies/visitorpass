# 0010: Visitor entry screens

Date: 2026-12-24
Status: accepted

## The server decides about the OTP

**Decision:** The app never asks what the OTP policy is. It sends the lookup without a token, and a
403 `otp_required` opens the OTP step; the lookup is then sent again with the token. The same
answer at check-in leads back to the OTP step, with the form kept.
**Why:** The policy can change at any moment (0009). A copy of it in the app could be out of date,
and no new endpoint is needed.
**Sending codes:** The first code goes out when the step opens. "Send code again" sends one more,
under the same server limits, and Back then Continue also works. This is for visitors only; guard
sign-in still has no resend (0008).
**Override:** The API does not say when it is open, so the app shows the button after 2 sends, 60
seconds, or when no more codes may be sent. The server has the last word (`override_too_early`).

## Consent and photo

**Decision:** The notice and its tick box are on the photo screen, and the camera stays off until
the box is ticked. The wording in `consent.js` is a placeholder with a version, which every visit
stores. It is there and not in the language files, so that text and version change together.
The camera is a file input with `capture`, which opens the phone's own camera app. The photo is
redrawn on a canvas, at most 1024 px on the long side, as a JPEG under 500 KB.
**Why:** The phone's camera needs no permission handling and no library. A canvas keeps pixels
only, so location data is dropped, and it also removes the extra data that the server refuses.

## One entry, one key

**Decision:** The entry is kept in memory only, above the screens, so it survives picking a gate
after `no_open_shift`. It is dropped on Cancel, Next visitor, sign-out and a lost session. Its
`Idempotency-Key` is made with it and used for every submit, even after an edit. If a lost reply had
in fact succeeded, a changed form then gets 409 and not a second visit, and the guard is told that
the entry may already be saved.

## Not in this slice

The host picker comes with step 4 or 5: no endpoint lists hosts for a guard yet, and nobody can add
hosts before the admin screens. Visits are saved without a host until then.

## Accepted limits

- If Android closes the browser while the camera is open, or the page is reloaded, the entry is
  lost and starts again, because nothing personal is stored on the phone.
- If that happens after a check-in whose reply was lost, the key is lost too, so entering the
  visitor again makes a second visit. (No longer at the same site: decision 0011.)
- The guard is told to check whether an entry was saved, but the on-site list to check it in comes
  with slice 3c.
- The 2 sends and 60 seconds are repeated in the app. If the server's values change, the button
  appears at the wrong moment, but the server still decides.
