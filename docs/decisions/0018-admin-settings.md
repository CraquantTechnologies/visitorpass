# 0018: Admin screen for client settings

Date: 2026-12-29
Status: accepted

This is slice 5c-3, the last part of 5c.
It partly replaces one earlier rule, whose files stay as they are: only the owner role could change
client settings (0009, repeated in 0016 and 0017). An admin now can too, on the Settings screen. The other
columns of `tenants` stay with the owner role, and so do sites, gates and admins.

## What the API role may write

**Decision:** Settings stay in one JSON column, `tenants.settings`, which holds only what differs from the
defaults. Migration 0010 gives `visitorpass_app` UPDATE on that column only: no INSERT, no DELETE and no
other column. The restrictive policy `tenants_app_update` checks before and after the change that the row
is the current client, whatever another policy allows later. The trigger `tenants_app_keeps_settings`
refuses the API role any change to a JSON key other than the five settings below. It does not affect the
owner role.
**Why:** A grant covers the whole column. Without the trigger it would also open keys that only the
operator may change, such as a plan or a feature flag later.
**Consequences:** A new setting for admins needs a migration that adds its key to the trigger. That is
deliberate. The way back to 0009 removes all three and leaves the stored settings as they are.

## The settings

| Setting | Default | Limits | A change applies |
| --- | --- | --- | --- |
| `otp_at_check_in` | off | on or off | at once |
| `otp_at_check_out` | off | on or off | at once, also to visitors inside |
| `allowed_country_codes` | `+91` | 1 to 10 codes; the first is the default code | at once |
| `approval_expiry_minutes` | 30 | 5 to 1440 | to links sent from then on |
| `guard_session_hours` | 6 | 1 to 12 | from each guard's next sign-in |

**Decision:** `guard_session_hours` is new. It replaces `SESSION_HOURS`, one value for all clients, which is
removed from the environment. The end of a session is fixed at sign-in and copied at every refresh, so an
open session keeps its end. To end one now, an admin uses "Switch off" on the guard's page (0017).

**Left out:** The display time offset is shown but not editable: the operator sets one value for all
clients (0014). The backup code lifetime stays in the environment. "Override allowed" is not built.

## Endpoints

**Decision:** `GET /api/v1/admin/settings` gives each setting's value, default and limits, and the time
offset. `PATCH` takes one or more settings, each with `value` and `expected_value`, the value the admin
saw. It writes all of them or none.

| Answer | When |
| --- | --- |
| 422 `setting_invalid` | a value cannot be used; names the setting and a reason: `unknown`, `wrong_type`, `out_of_range`, `bad_code`, `duplicate`, `empty` or `too_many` |
| 409 `setting_changed` | the value in effect, which can be a default, is not the expected one; names the first setting that differs, with its current value |

A setting that already has the new value is left alone, whatever was expected, so a request whose reply was
lost can be sent again.

**Audit:** One `settings.changed` for each setting that really changed, with the admin as actor and the old
and new value. Country codes are stored as `91.971`, as in 0009.

## One function writes

**Decision:** The API and `vp set-setting` both use `change_settings` in `app/services/tenant_settings.py`.
It checks the values, locks the client's row, compares `expected_value`, writes and audits. `vp` sends no
expected value, so it overwrites what is there.
**The lock** is `FOR NO KEY UPDATE`. Changes to one client still wait for each other. A plain `FOR UPDATE`
deadlocked in a test: a gate action holds the audit chain while it needs the client's row for a foreign
key, and a settings change takes the two the other way round.
**Why one function:** Every gate action reads the settings, so a bad stored value would stop the gate.

## Screen

**Decision:** Settings is the seventh and last menu item. "Save changes" sends only what was edited. Risky
changes raise one question that lists what follows:

| Change | Consequence shown |
| --- | --- |
| OTP at check-in on or off | every new visitor needs an OTP to enter, or none does |
| OTP at check-out on or off | visitors already inside need an OTP to leave, or none does |
| A country code removed | new entries with it are refused at once; visitors inside can still check out |
| Another default code | the same typed digits become a different number, so returning visitors may not be found |

The question is on the screen only. The server knows nothing more to ask about, and `expected_value`
already proves what the admin saw. After a 409 the screen reads the settings again, says what changed and
keeps the admin's edits to other settings.

**Guard app:** The hint under the mobile field no longer says "10 digits for India". It names no country,
because the default code is a setting.

## Tests

60 backend tests in two new files, against a real PostgreSQL: the grant, policy, trigger and way back of
migration 0010, every refusal, two admins at the same moment in both orders, and the lock against the audit
chain. The session length is tested with the sessions. 33 frontend tests cover the screen.

## Known gaps and open items

- Fast2SMS sends to Indian numbers only. A default code of another country works only through MSG91.
- PostgreSQL's own error text can include the parameters of a statement, so a failed settings write could
  put setting values in the server log. They are numbers and codes, not personal data.
- Country codes are one text field, and their order matters. A list with "Make default" would be clearer.
- Settings events have no site, so the Audit screen shows them only under "All sites". A line on the
  Settings screen says so.
- The menu with seven items was checked by eye at 360 px by the developer. The automated test checks the
  wrap rule, not the layout.
- Migration 0010 has not been tried on a copy of real data.
- The Hindi texts for the mobile hint, `setting_changed` and `setting_invalid` are drafts and need a Hindi
  reader.
