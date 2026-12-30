# 0022: The admin screens and the host's page get the same look

Date: 2026-12-31
Status: accepted

This is slice L3. It builds on 0020 (tokens and themes) and 0021 (the guard screens' look).

**Why:** A demo goes from the gate to the host's phone and then to the admin screens. All three should look
like one product.
**Scope:** Look and feel only, frontend only. There is no new logic, text, endpoint, migration or dependency.
The admin screens stay in English only. The dashboard chart is not part of this slice.

## One shared look

**Decision:** The rules for buttons, headings, error boxes, answer boxes and the top bar no longer start with
`.guard`; they apply to every page. Only what the guard alone needs stays under `.guard`. `Icon.jsx` and the
wordmark moved from `frontend/src/guard/` to `frontend/src/ui/`.
**Why:** 0021 kept the look under `.guard` only so that the other pages would not change before this slice.
Two copies of the same rules would drift apart.

## Red for what takes something away

**Decision:** The button that does it is solid red; the button that leads to it has red text. The host's
"Approve now" is accent blue, like the main button of any other screen.

| Screen | Red |
| --- | --- |
| Visit | "Force out" |
| Host, Guard | "Switch off" |
| Devices | "Block phone" |
| Host's page | "Reject" |

The guard's "Force out" stays blue, as in 0021. The contrast test now covers red text on the card and on the
page, and the text on a red button, in both themes.

## Admin screens

- **Header:** wordmark, name and client on top, then the menu, with the open page filled in blue. The site
  filter, the theme and "Sign out" stand together. On a phone the seven menu items wrap; none is hidden.
- **Sign-in screens:** a large wordmark above one card. There is still no theme dropdown (0020).
- **States:** a badge with a word and an icon, as at the gate. `frontend/src/admin/Status.jsx` holds the
  colour and icon of each state. "Not asked" stays plain text.

| Colour | States |
| --- | --- |
| Green | Inside, Approved, Active, Not blocked |
| Amber | Waiting, Approved for later, No answer |
| Red | Forced out, Rejected, Blocked |
| Grey | Left, Switched off |

- **Dashboard:** each number is a tile with an icon. Where the number had a link, that link now covers the
  whole tile. The other tiles cannot be clicked.
- **Lists:** cards on a phone, a table from about 1,080 px. The table's heading stays in sight while the page
  scrolls. The table has no scroll box of its own.
- **Forms and details:** every section is a card. A question before saving has an amber edge. A temporary PIN
  or backup code is large, in a box with a blue edge.

## The host's page

The request is a ticket: the visitor's name and company, a dashed line, then purpose, site, gate and time.
The name and company are the heading of the ticket, so they have no labels. The answer is a large coloured
box with an icon. A link that does not work gives an amber box.

**Privacy:** The top bar shows only "VisitorPass", not the client's name. The handling of the link's token
did not change: it stays out of the address, the browser storage and the console.

## Tests

The existing frontend tests pass; only the contrast test has new pairs. The test browser has no layout, so
the fit was checked once by hand: saved copies of 49 screens, with made-up data, in Chrome on a computer.

- At 360 px nothing scrolls sideways and touch targets are at least 44 px, also with the seven menu items
  and on the host's page in Hindi.
- At 1,080 and 1,280 px nothing is wider than the page.
- The guard's sign-in, details, pass and home look exactly as before, in both languages and themes.

## Left for the polish slice

- The size of the photo on the pass, and the thin line under it in the dark theme (0021).
- A status badge beside the visitor's name on the visit page.
- The table on tablets, which show cards until about 1,080 px.
- Nicer empty lists.
- The tall admin header on phones, which fills about half of the first screen: a folding menu or a more
  compact header.
- A faint outline on the menu items that are not open, so that they read as buttons.

## Known gaps and open items

- The look has not been checked on a real phone.
- The heading that stays in sight and the click on a whole tile have not been tried in the running app.
- Not every screen has been looked at in the dark theme.
