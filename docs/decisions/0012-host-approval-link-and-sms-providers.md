# 0012: Host approval link, host search and the SMS providers

Date: 2026-12-26
Status: accepted

## A pending visit is a normal visit

**Decision:** Choosing a host at check-in asks them for approval, but the visit is `checked_in` at
once. The approval is a separate record (`visit_approvals`) and never blocks check-in, check-out or
force-out: the guard sees the answer and decides. This replaces the earlier design, where the visit
was `pending_approval` and the visitor waited outside.
**States:** `none` (no host, or a host without a mobile), `pending`, `approved`, `approved_from` (not
before a time within 24 hours), `rejected` and `expired`. A resend moves `expired` back to
`pending`, because the visitor is already inside and the guard could not ask again otherwise. The
three decided states are final.
**Expiry:** applied when a record is read or used, since there is no job runner yet. The first
request to notice it writes `approval.expired`. The time is fixed at each send, from the client
setting `approval_expiry_minutes` (default 30, 5 to 1440); a change applies to later links only.

**Consequences:** A visitor counts as on site even if the host then rejects them. If nobody looks,
the audit event of an expiry comes late; `expires_at` keeps the true time.

## The link

**Decision:** The SMS holds `https://<app>/a/#<token>`. Browsers never send the part after the # to a
server, and API calls carry the token in the request body, never in a URL, because access logs print
URLs. The page (4c) must remove the fragment from the address bar after reading it.
The token is 128 random bits; only its SHA-256 is stored (`approval_links`, one row per send). A
resend stops the old link, and so does disabling the host or changing their mobile. Looking at a
link does not use it up, so the preview in an SMS app is harmless.
**One decision per link** replaces the `Idempotency-Key` for the host, since stored keys belong to a
guard. A second try gets 409 `link_used` with the first answer, in case that reply was lost.

## Finding the tenant from a link

**Decision:** A host has no login, so row-level security would hide every link. The function
`tenant_id_for_link(bytea)` turns the hash of a token into the ID of its active tenant and returns
nothing else. It is SECURITY DEFINER with a fixed `search_path`, revoked from PUBLIC, and executable
by `visitorpass_app` only. `app.db.resolve_link_tenant` is its one caller and, after
`resolve_tenant_code` (0007), the second and last read outside `tenant_session`. Everything after it
runs in that tenant's session.
**Consequences:** Row-level security is forced on the owner too, so the function needs the policy
`approval_links_owner_lookup`: `visitorpass_owner` may SELECT all links. The table holds IDs, hashes,
times and codes, no personal data. The app role gains nothing, and a test proves it.

## Host search

**Decision:** Guards find hosts with `POST /hosts/search`, not a GET, because the typed text may be a
mobile number and URLs are logged. The reply has the ID, name and department, never the mobile or
email. Hosts are added with `app.cli`; the audit trail says which field changed, with old and new
values for the site and the active flag only.

## Sending the SMS

**Decision:** A host's link goes out after the commit and after the reply, so a check-in never waits
for a provider. The primary gets 5 seconds, then the fallback gets 5. OTPs use the same two
providers, but the guard still waits for the result. Only a provider's documented success counts as
sent; everything else goes to the fallback.
The SMS names the site and never holds the visitor's name or mobile. The name is free text, so a
mobile could be typed there.
**Limits:** 60 seconds between sends, 5 links per visit, and 30 links per host an hour. When the host
limit is reached, a check-in still succeeds, and the guard sees `pending` with `sms_status`
`limited` and no link sent. A resend gets 429 `link_limit_reached`, and an earlier link still works.
**Consequences:** A primary that times out may still deliver, so a host can get the same link twice.
If the backend stops between the commit and the SMS, the status stays `queued` and the guard resends.

## Left out of 4a

- Guard approval by phone or in person, and visit cancel: not needed for the host link.
- `sms_log` and delivery receipts: nothing is really sent before the provider trial (step 10).
- Circuit breaker: the 5-second limit and the fallback cover an outage; the trial shows if it is
  needed.
- Provider choice per client: one choice in the environment is enough until a client needs another.
- Per-IP limit on the public link endpoints: security slice. A 128-bit token cannot be guessed.

## Open items

- **Unproven until the step 10 trial**, marked `UNPROVEN` in the code. MSG91: `template_id` or the
  older `flow_id`, whether a + is accepted in the number, whether `sender` is needed, and the HTTP
  status and body of an error. Fast2SMS: numbers outside India, and the body of an error.
- Fast2SMS gets Indian numbers only, so as the fallback it is no backup for other numbers.
- The DLT operator must accept a link with a #. The templates need approval, and MSG91's must name
  their variables `code`, `site` and `link`.
- The Hindi error texts have not been read by a Hindi speaker yet.
