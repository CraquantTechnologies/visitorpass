# 0016: Admin host screens, and what the API may write to hosts

Date: 2026-12-28
Status: accepted

This is slice 5c-1. Guards, devices and settings follow in later parts of 5c.
It replaces the rule that only the owner role, through `app.cli`, writes hosts (0012 and the grants of
migration 0003). The owner-only rule of 0009 for client settings still holds.

## What the API role may write

**Decision:** Migration 0008 gives `visitorpass_app` narrow rights on `hosts`:

| Command | Allowed |
| --- | --- |
| INSERT | 7 columns: `id`, `tenant_id`, `name`, `mobile`, `email`, `department`, `site_id` |
| UPDATE | 6 columns: `name`, `mobile`, `email`, `department`, `active`, `site_id` |
| DELETE | never; a host is switched off |

Two restrictive policies, `hosts_app_insert` and `hosts_app_update`, check the client again. A row must
pass them as well as the existing policy, so a wider policy added later cannot open another client's
hosts. The update policy checks the row before and after the change.
**Why:** The admin screens go through the API, which must not hold the owner's rights. The API can
neither move a host to another client nor change its ID.
**Consequences:** The `vp` host commands stay and still run as the owner.

## Mobiles

**Decision:** The admin screens and their endpoints show only the last 4 digits of a host's mobile. A new
number is typed in full in a field of its own, which is never filled in. Names and mobiles are sent only
in request bodies, never in an address, and never kept in the browser's storage.
**Duplicates:** A number that another host of the client has is a question, not an error: 409
`host_mobile_in_use` with that host's ID, name and active state. "Save anyway" sends the same request
with `confirm_duplicate`, and two hosts then share the number. Hosts that are switched off count too,
because the admin may only need to switch that one on again. `vp` does not ask.

## Sites

**Decision:** The admin screens refuse a site that is inactive or belongs to another client: 404
`site_not_found`. `vp` does not make this check.
A host whose site was closed since can still be edited; the site is checked only when it changes.
"All sites" is a deliberate choice: the API requires `site_id`, where null means every site. The form
starts at the site in the filter, or at "Choose a site" if that is "All sites" or an inactive site.

## Changes, audit and links

**Decision:** Only fields that really differ are written. Adding a host writes one `host.created` event.
A change writes one event per changed field: `host.disabled` for switching off, otherwise
`host.updated`. The actor is the admin, or `system` for `vp`.
The trail never holds a name, mobile, email or department, only that the field changed. For the active
flag and the site it also holds the old and new value.

| Change | Links already sent | Sending again |
| --- | --- | --- |
| Switched off | stop working | refused, `host_not_found` |
| New mobile | stop working | goes to the new number |
| Moved to another site | still work | refused for a visit at the old site, `host_not_found` |

Switching a host on again does not bring old links back.

## Tests

Frontend 400 passed, lint clean, and the hand test of the screens passed. The backend tests cover the
rules above against a real PostgreSQL, including the grants, the policies and the way down and up again
of migration 0008.

## Known gaps and open items

- The Hindi texts for `site_not_found` and `host_mobile_in_use` are drafts and need a Hindi reader. The
  admin screens themselves are in English only.
- The duplicate question on the screen was tested together with a real server only by hand. The frontend
  tests use a fake API; the server's side has its own tests.
- The menu with seven items was seen at 360 px only with two items added in the browser console. Look
  again when Guards and Settings are built. The automated test checks the wrap rule, not the layout.
- The database does not enforce the duplicate question: two admins who save the same new number at the
  same moment may both get no question.
- Adding a host takes no `Idempotency-Key`. If the reply is lost, trying again brings the duplicate
  question with the same name.
