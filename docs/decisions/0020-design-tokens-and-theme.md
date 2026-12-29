# 0020: Design tokens and a light or dark theme

Date: 2026-12-30
Status: accepted

This is slice L1, the first of the look slices. It is frontend only: no logic, endpoint or migration changes.

**Scope:** Phase 1 was frozen on 21 December 2026, without a theme. The owner requested this change in
writing on 30 December 2026, and it was accepted.
**Why:** The app needs a clean, modern look for demos. Guards also work in dark cabins and on night shifts,
where a bright screen is tiring, so each device can choose light or dark.

## Colours are tokens

**Decision:** Every colour is a CSS variable in `frontend/src/theme/tokens.css`, named for its job, for
example `--card` or `--bad`. The radius, spacing, shadow and font stacks are there too. `styles.css` and the
components hold no colours of their own.

The dark values are in the file twice: once for the system setting and once for a manual choice. Plain CSS
cannot share one block of values between a `prefers-color-scheme` rule and a `data-theme` rule, so they
appear twice and a test compares them.

- **Status:** inside and approved are green. Waiting, "approved from" a later time and expired are amber.
  Rejected and "Forced out", which was amber before, are red. Left is grey. The words still say it; the
  colour only helps.
- **Edges:** `--control` is a stronger edge for fields and buttons. The pale `--border` is for cards only:
  its contrast of about 1.2:1 is too weak to show where to tap in sunlight.
- **Contrast:** text has at least 4.5:1 against its background in both themes. A test calculates it.

**Exceptions:**

- The QR code stays black on white in both themes, so that phones can scan it.
- The app icon and the manifest stay navy (`#1f3a5f`) for now.

## Choosing the theme

**Decision:** A dropdown with System, Light and Dark. System is the default and follows the device.

| Where | Theme dropdown |
| --- | --- |
| Guard screens and the host's page | in the top bar, beside the language switch |
| Admin screens after sign-in | in the header, beside "Sign out" |
| Admin sign-in screens | none; they follow the stored choice or the system |

**Why a dropdown:** Three more buttons do not fit beside the language switch on a 360 px phone.

**Storage:** The browser stores only `light` or `dark`, under `visitorpass.theme`. System removes the value.
The choice belongs to the browser, not to the person, so the guard and admin screens on one device share it.
Where the browser cannot store it, it holds until the page is closed.

**No flash:** `frontend/public/theme-init.js` sets the chosen theme before the first paint. It is a file and
not an inline script, so a content security policy can stay strict later.

**Browser bar:** Its colour follows the page. The two page colours are therefore also in
`frontend/index.html` and `src/theme/theme.js`. Tests compare them with the tokens.

## Fonts

Inter comes first in the font stack, but no font file is included. Until the font slice it shows only on
devices where it is already installed; others use their system font. This slice adds no dependency.

## Tests

The frontend tests cover the default, both choices and a reload, System again, a browser that cannot store,
the admin header and the browser bar. They also check the stylesheets: equal dark values, only known tokens,
no stray colours and the text contrast.

## Known gaps and open items

- The Hindi texts of the theme dropdown are drafts and need a Hindi reader.
- The look has not been checked on a real phone. The test browser has no layout, so the fit of the top bar at
  360 px is not tested either.
- Cards have a pale edge. It must be checked in sunlight.
- Two existing frontend tests, one for the admin sign-in and one for the approval on the pass, timed out once
  while lint and a build ran at the same time. They passed when the suite ran alone.
- Font files, the dashboard charts and the restyled screens come in later slices.
