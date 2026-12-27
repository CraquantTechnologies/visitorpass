# 0013: Admin sign-in

Date: 2026-12-26
Status: accepted

## Accounts and roles

**Decision:** An admin is a `users` row with role `admin`; a site on it means nothing, because an
admin sees every site of their client. The password and authenticator state are in
`admin_credentials`. The app role may read and change those rows but not add one, so a bug in the
API cannot make somebody an admin. Only the command line, as the owner role, creates, resets,
disables and lists admins.
Every endpoint asks for a guard or an admin. `tests/test_route_roles.py` walks all of them and fails
for a new one without a role check.

## Password, then a code, every time

**Decision:** A password of 12 to 128 characters, without regular expiry or a forced mix of
characters: length helps more, and the code is a second barrier. Refused are the login and the
company code inside it (from 4 characters on, since shorter ones turn up by chance), "visitorpass",
fewer than 4 different characters, and rows such as 123456789012. Hashed with argon2 like PINs. A
temporary password works for 72 hours and must be replaced at the first sign-in.
The code is TOTP (RFC 6238: SHA-1, 6 digits, 30 seconds), written with the standard library. One step
before and after the current one is accepted, and each code works once.
**Pending token:** 10 minutes, renewed at each step. It is tied to the password it was given for and
to one authenticator set-up. No access token exists before the code is right.

## The authenticator's secret is not stored

**Decision:** The secret is HMAC-SHA256(`ADMIN_AUTH_KEY`, tenant, user, set-up ID), cut to 20 bytes.
The database holds only the random set-up ID. The key also keys the hashes of the recovery codes.
**Why:** A copy of the database alone gives no codes, and no encryption package is needed.
`OTP_HMAC_KEY` was not reused, because changing it today breaks only codes that live for minutes.
**Consequences:** Changing or losing `ADMIN_AUTH_KEY` ends every authenticator and recovery code;
each admin then needs `reset-admin-totp`. Whoever has both the key and the database can compute the
secrets.

## Set-up and recovery

**Decision:** Ten recovery codes are shown once. The authenticator is turned on only when the admin
confirms that they are saved, so a closed page or a lost reply means setting up again, not an admin
without codes. Set-up is refused while an authenticator is on; otherwise the password alone would be
enough. A recovery code gives a full sign-in and leaves the authenticator as it is.
`reset-admin-totp` also gives a new temporary password. Whoever knew the old one could otherwise
register their own phone.
The QR code is drawn in the browser with `qrcode-generator` (exact version 2.0.4, no dependencies).
The secret and link are shown as text too.

## Failures and locks

**Decision:** A wrong password, an unknown, disabled or locked account all give
`invalid_credentials` after exactly one hash check, so neither the reply nor its time tells whether a
login exists. The sign-in page always mentions the lock, since the reply cannot.
5 wrong passwords or codes lock the account for 15 minutes, as for guards. 20 wrong codes without a
completed sign-in block it until `reset-admin-password`. Only someone with the right password gets
that far, so an outsider cannot block an admin this way.

## Sessions

**Decision:** 8 hours in all, 30 minutes without use, one session per admin. Tokens rotate as in 0007.
Unlike a guard's, an admin's session is looked up on every request, so signing out, a reset or
disabling counts at once. `sessions.last_used_at` is written at most once a minute.
The browser keeps the refresh token in sessionStorage under its own key, apart from a guard's.

## Audit

**Decision:** The `auth.*` events of guards with actor type `admin`, plus `auth.password_changed`,
`auth.password_reset`, `auth.totp_enrolled`, `auth.totp_reset`, `auth.recovery_code_used`,
`user.disabled` and `user.enabled`.

## Accepted limits and open items

- No limit per IP address (security slice). Someone who knows a login can keep it locked, and each
  try costs the server a password hash.
- A duplicated browser tab copies the refresh token. Using both tabs can end the session.
- A script running in the page could read the refresh token, as in 0008.
- An admin cannot yet change their own password, get new recovery codes or move to a new phone
  without the operator.
- Admin texts are in English. New backend error codes have Hindi texts that need a reader.
