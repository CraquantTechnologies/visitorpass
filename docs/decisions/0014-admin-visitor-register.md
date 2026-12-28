# 0014: Admin visitor register, visit detail and CSV export

Date: 2026-12-27
Status: accepted

This is slice 5b-1. The dashboard, the reports and the audit screen follow in 5b-2.

## Search and export are POST requests

**Decision:** `POST /admin/visits/search`, `POST /admin/visits/export` and `POST /admin/hosts/search`
take their filters in the body. `docs/design.md` had GET for the register and its export; its text
now says POST.
**Why:** The search text can be a name or a mobile, and access logs print addresses.
**In the browser:** The filters that hold nothing personal are in the address, so reload and Back
work. The search text is in memory only and is gone after a reload. Nothing refreshes by itself:
each request counts as use, and would switch off the sign-out after 30 minutes.

## Search

**Decision:** The text is part of a visitor's name or company, exactly 4 digits for the end of the
mobile, or a full mobile. The full mobile is for people who ask for their data. The client's
allowed country codes complete a number typed without one.

## Full mobile and photos

**Decision:** The visit detail shows the full mobile as soon as it opens, and every opening is
audited as `visit.viewed`. The list gets only the last 4 digits; the database cuts the number, so the
rest never leaves it. The CSV is the only other place with full mobiles.
Photos come through the API (`GET /admin/visits/{id}/photo/entry` and `/exit`), not as signed links,
like the guard's photo view. The page loads one only when the admin asks for it. Each look is audited
as `photo.viewed` with `entry` or `exit`. A photo that is missing gives 404 and is not audited.
**Consequence:** An admin who opens many visits adds many rows to the audit trail. The timeline of a
visit shows only the latest 20 looks.

## Days and times

**Decision:** Stored times stay UTC. The admin's days, screens and CSV times use one offset for all
clients, the setting `DISPLAY_UTC_OFFSET_MINUTES` (`app/settings.py` and `.env.example`, default 330,
which is India). A day runs from midnight to midnight at that offset, and filters go by the check-in
time. The CSV's headers name the offset, for example `Check-in (UTC+05:30)`. The screens get it from
`GET /admin/filters`, so the setting of the computer does not matter.
**Why:** India has no summer time, so a fixed offset is right and needs no time-zone data. A client
in another time zone will need a setting of their own.

## Limits

| What | Limit |
| --- | --- |
| Rows of one export | 50,000; above that nothing is exported: 422 `export_too_large` |
| Days of the register | 366 |
| Days of an export | 92; the same for the reports and the audit screen in 5b-2 |
| First view | the last 7 days |
| Exports at the same time | 2 per server process; a third gets 429 `export_busy` |

A search for a full mobile needs no days, and neither does opening a visit by its ID. An export
always needs days. The file is built in memory and never written to disk.

## The CSV

**Decision:** One function, `safe_cell` in `app/csv_export.py`, makes every cell safe, headers and
numbers included. If the text starts with `=`, `+`, `-`, `@`, a tab or a carriage return, also after
leading spaces, it gets an apostrophe in front, so that a spreadsheet does not run it as a formula.
Mobiles start with + and so become `'+919876543210`. That also keeps Excel from rounding them; some
programs show the apostrophe.
Every cell is quoted, lines end with CRLF, and the file is UTF-8 with a byte-order mark, so that Excel
reads Hindi names.
The last 4 characters of an ID are on the detail page only, not in the CSV.

## Audit

**Decision:** An export is audited as `export.csv` with entity type `visit_register`, in the
transaction that reads the rows, with the site if one was chosen. Its payload is `rows_exported`,
`date_from` and `date_to`. A refused export is not audited. The search text is never stored.
**New payload keys (0006):** `date_from` and `date_to` show what left the system; `photo` shows which
photo of a visit was looked at.

## Migration 0007

**Decision:** Indexes only, no table changes: `visits_site_check_in_idx`, `visits_visitor_idx`,
`visits_check_out_at_idx`, `audit_events_occurred_at_idx` and `audit_events_entity_idx`.
**Note for step 9:** The migration builds them the plain way, which stops writes to the table
meanwhile. Before a live client they must be built with `CREATE INDEX CONCURRENTLY`.

## Tests

Backend 657 passed, frontend 332 passed, lint clean. The frontend tests do not check the layout.

## Known gaps and open items

- **Performance** was measured on 2026-12-28 on a scratch database with 300,000 visits and 2,000,000
  audit events, on a local computer, not on Azure. Times are medians of three runs.
  - All five new indexes are used. Two of them, `visits_check_out_at_idx` and
    `audit_events_occurred_at_idx`, are for 5b-2 and were checked with stand-in queries.
  - The register's pages and filters, the search by full mobile and the visit detail take less than
    0.05 s.
  - A rare name takes 0.48 s and the last 4 digits 0.42 s over 366 days. Both read the whole date
    range, so they get slower as it holds more visits.
  - An export takes 2.9 s for 30 days (22,000 rows) and 6.1 s for 60 days (45,000 rows). A refused
    export of 92 days takes 6.3 s, because it builds the rows before counting them.
- Follow-up: count the rows before building an export, so that a refusal is quick.
- Follow-up: measure again on Azure.
- Local development: `docker-compose.yml` sets no `shm_size`, so the database has Docker's default of
  64 MB of shared memory. A parallel `VACUUM` on big tables can fail with "No space left on device";
  `VACUUM (PARALLEL 0)` avoids it.
- An OTP override is recorded before the visit exists. The visit shows its reason and note, but its
  exact time is not on the timeline.
- An overdue approval becomes `expired` only when it is read, for example by opening the visit. The
  list, and later the dashboard, only count it as expired and write nothing.
- Guards type purposes and notes freely, so these can hold personal data, also in the CSV.
- Once downloaded, a CSV is out of our control. The audit trail shows who exported and how much.
- After a reload, a host chosen as a filter is shown without the name, because the address holds only
  the ID.
- Not in 5b-1: the dashboard, the approval and override reports, the audit screen and the audit
  verification (all 5b-2); force-out by an admin (a small step of its own, later); exports of the
  reports (not planned).
- The admin screens are in English only. The only new Hindi texts are those for `export_busy` and
  `export_too_large`, and they need a Hindi reader.
