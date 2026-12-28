# 0015: Admin dashboard, reports, audit screen and chain verification

Date: 2026-12-28
Status: accepted

This is slice 5b-2. It builds on the register (0014) and the audit chain (0006). It needs no
migration: the indexes of migration 0007 serve it.

## Audit search and export are POST requests

**Decision:** `POST /admin/audit/search` and `POST /admin/audit/export` take their filters in the body.
`docs/design.md` had GET for both; its text now says POST. The search finds part of the name of the
guard, admin or host who acted, or a full ID: what the event is about, who acted, or an ID in the
event's details, such as a gate's.
**Why:** The search text can be a name, and access logs print addresses. It is only in the request's
body and in the browser's memory, never in an address, in the browser's storage or in the console.
**Consequence:** The trail stores no names. They are looked up while reading, so an old event shows the
name a person has today. A visitor's name or mobile finds nothing.

## Dashboard

**Decision:** Six numbers and the check-ins of each hour, for today at the display offset (0014), for all
sites or one. Nothing refreshes by itself; there is only a Refresh button.
Waiting for a host means not answered, not overdue, and the visitor is still inside. Overrides count at
an entry by its check-in time and at an exit by its check-out time.
Visits, inside now, waiting for a host and overrides link to the rows behind them. Check-outs and
forced-outs have no link, because the register filters by check-in time.
**Why no auto-refresh:** Each request counts as use, and would keep an unattended session open.

## Reports

**Decision:** `GET /admin/reports/approvals` counts by state, and `GET /admin/reports/overrides` by
reason code, each with the rows behind the counts. They are GET, because their addresses hold only IDs,
codes and days. The counts cover all the days and the chosen site; a state or reason narrows the rows
only.
Approvals per guard and per host, which `docs/design.md` had promised, are a wishlist item.
The overrides report leaves out the visitor's name: "Open visit" shows it, and that is audited. It says
whether a photo exists (`has_photo`) from the visit's row, and does not check the file. Today it always
says yes, because every entry and every exit override needs a photo.
**Personal data:** Override notes are typed freely by the guards and can hold personal data. They are in
this report, the visit detail and the register's CSV, never in the audit trail.

## Limits

| What | Limit |
| --- | --- |
| Days of a report, an audit search or an audit export | 92 |
| Rows of one export | 50,000; above that nothing is exported: 422 `export_too_large` |
| Exports at the same time | 2 per server process, register and audit together; a third gets 429 `export_busy` |
| Events of one verification request | 5,000 |
| Life of a verification position | 1 hour; after that 422 `audit_position_invalid` |

**Decision:** Both exports count the rows before building the file, so that a refusal is quick. For the
register this was a follow-up of 0014.

## Verification of the chain

**Decision:** `POST /admin/audit/verify` checks 5,000 events and returns a position for the next request.
It looks for a missing event, a broken link and changed content, and stops at the first broken event.
The first request fixes the newest event as the end, so a run always ends; later events belong to the
next run. The position is a signed token for this client and admin, good for 1 hour.
**Why signed:** Otherwise a caller could skip events and still have a complete check written to the trail.
**Why no lock:** The check only reads. Events never change, and appending holds the client's audit lock
until it commits, so once the last event is visible, all events before it are too, and a gap is a real
one. Only the closing `audit.verified` event takes that lock, in a short transaction of its own after the
hashing.
**Why 5,000, with a pause:** The screen waits as long as each request took before it sends the next one.
Measured on 2026-12-28 on a local computer, with one guard's requests in the same process:

| Events per request | One request during gate traffic | Gate request, no pause | Gate request, with the pause |
| --- | --- | --- | --- |
| no check running | – | 30 ms | 37 ms |
| 20,000 | 3.5 s | 151 ms | 39 ms |
| 5,000 | 0.7 s | 117 ms | 41 ms |

These are medians of two separate runs; the first line is each run's own comparison. Over all
sizes tried, 2,000 to 20,000, the slowest gate request was 319 ms. The pause helps more than the size, and the smaller size keeps each slow stretch
short. The price is time: 2,000,000 events take very roughly 15 minutes, an estimate and not a
measurement.
**This must be measured again on Azure** before a live client.

## Audit

**Decision:** Only exports and verification runs are audited. Opening the dashboard, the reports or the
audit screen is not.
An audit export is `export.csv` with entity type `audit_trail` and the payload of the register's export.
The search text is never stored.
A run that reaches the end or finds a break writes one `audit.verified` event, entity type `audit_trail`,
with `result` (`ok` or `broken`), `events_checked` and, for a break, `broken_seq`. A run that is stopped
or left before that, without having found a break, leaves no event.
**New payload keys (0006):** `events_checked` shows what the run covered, and `broken_seq` where it broke.

## Tests

Backend 722 passed, frontend 370 passed, lint clean, and the hand tests passed. The full backend run was
repeated after the size change and passed. The frontend tests do not check the layout.

## Known gaps and open items

- Verification is processor work in the API process, so gate requests are slower while a request runs.
  The pause is made by the screen; the server does not enforce it.
- It cannot see that the newest events were deleted before a run started. That needs the anchoring of the
  security slice (0006). The screen says so.
- It stops at the first broken event, so nothing after that is checked.
- An override that never led to a visit is in the audit trail only, not in the report or on the
  dashboard.
- An audit export of a busy client can pass 50,000 rows in far less than 92 days. The admin then needs
  fewer days or more filters.
- The speed of the audit list, the audit export and the reports was not measured on a large database.
- Follow-up: measure the verification again on Azure.
- Wishlist: approvals per guard and per host.
- The admin screens are in English only. The new Hindi text for `audit_position_invalid` needs a Hindi
  reader.
