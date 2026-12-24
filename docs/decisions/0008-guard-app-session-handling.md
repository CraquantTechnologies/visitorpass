# 0008: Guard app session handling

Date: 2026-12-23
Status: accepted

**Decision:** The access token is kept in memory only; the refresh token is in localStorage. Exactly one refresh runs at a time: concurrent callers wait for the same promise, and a browser lock covers other tabs. A request is retried once, and only after a 401 `not_authenticated`.
If the server refuses a refresh, the app clears the tokens and shows sign-in with a short message. If only the network or the server fails, it keeps the token, shows the error and offers a retry button; after a network failure it first retries straight away by itself. The old token works again only inside the 30-second retry window (0007); after that the server treats it as reuse and ends the sign-in.
Guard sign-in has no resend button: Back and the PIN send a fresh OTP. PINs are typed on an on-screen pad with no input element.

**Why:** Refresh tokens rotate and reuse ends the whole sign-in, so two parallel refreshes would sign the guard out. A signal drop at the gate must not cost a new PIN and OTP. With no PIN input, the browser has nothing to save or autofill.

**Consequences:** Accepted limits: (1) a script running in the page could read the refresh token from localStorage; the security slice is to mitigate this. (2) Sign-out without a network clears the phone, but the server session lives until it ends (6 hours at most) and the shift stays open until the guard's next sign-in. (3) If the reply to a refresh is lost and the network stays down for more than 30 seconds, the guard has to sign in again.
