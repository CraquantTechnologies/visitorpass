# 0021: A new look for the guard screens

Date: 2026-12-30
Status: accepted

This is slice L2. It builds on the tokens and themes of 0020 and restyles every guard screen.

**Why:** The app needs a clean, modern look for demos. The guard screens come first, because a demo starts
at the gate. The admin screens and the host's page follow in L3.
**Scope:** Look and feel only. There is no new logic, endpoint, migration or dependency. The steps and rules
of 0010, 0011 and 0012 do not change. The pass shows three more facts, see below.

## Only the guard screens change

**Decision:** The guard screens are wrapped in an element with the class `guard`. Every rule that changes a
shared part, such as a button or a form, starts with `.guard`. New parts have classes of their own, such as
`ticket` and `badge`, which only the guard screens use.
**Why:** The guard, admin and host pages share one page frame and one stylesheet. This way the other two
keep their look until L3.
**Note, slice L3 (0022):** The shared look has moved out of `.guard` and now applies to every page. `Icon.jsx`
and the wordmark have moved to `frontend/src/ui/`.

## Header and wordmark

- **Wordmark:** a placeholder until there is a logo: a rounded blue square with "VP" and the word
  "VisitorPass", made of text and CSS only. It is large on the sign-in screen and small in the header of the
  others. On a narrow phone the header shows only the square, because the theme and the two languages fill
  the rest of the line. Screen readers still read the word.
- **Gate line:** during a shift, "Gate: Main gate" with a pin stands under the header of every screen.

## Icons, badges and answers

**Decision:** The icons are drawn by hand as inline SVG in `frontend/src/guard/Icon.jsx`. They take the
colour of the text beside them and are hidden from screen readers, because the words say the same.
A status is always a word and an icon, never only a colour.

| Status | Look |
| --- | --- |
| Inside | green badge with a person |
| Left | grey badge with a door and an arrow |
| Approved | green box with a check |
| Waiting, "approved, wait until" and expired | amber box with a clock |
| Rejected | red box with a cross |
| An error | soft red box with a "!" sign |

Every card of "Who is inside" has the "Inside" badge. It says nothing new there, but the cards look the same
on every screen.

## Buttons

The main button of a screen is accent blue, also "Force out" on the form that closes the visit. Other buttons
are quieter, with a thin edge, and so is "Force out" on the cards of "Who is inside". "New visitor" on Home
is a large blue tile.

## The visitor pass as a ticket

**Decision:** The pass and the checked-out screen start with a green check and a large headline, "Checked in"
or "Checked out". Below it is a ticket: who it is, a dashed line, then the facts. The card that the guard
confirms before a check-out is a ticket too.

| Ticket | Above the line | Below the line |
| --- | --- | --- |
| Pass | photo, name, company, "Inside" | host, purpose, last 4 digits of the mobile, check-in time, gate |
| Confirm card | name, company, "Inside"; the photo stands above the ticket | visitor type, entry gate, inside since, host |
| Checked out | name, company, "Left" | exit gate, time |

**Privacy:** Company, purpose and the last 4 digits are new on the pass. They come only from the entry that
the guard has just typed, which is in memory and is replaced for the next visitor. They never go to browser
storage, a URL or the console, and the full mobile is never on the pass. A test checks all of this. The guard
lists and the confirm card still show no part of the mobile.

**No pass number:** The backend has none. A part of the visit ID would look like one, but nobody could find
the visit with it in the register.

## Tests

The existing frontend tests pass without a change. One new test covers the privacy of the pass. The test
browser has no layout, so no test checks the look or the fit at 360 px.

## Known gaps and open items

- The Hindi texts for "Mobile" and "Check-in time" on the pass and for the two badges are drafts and need a
  Hindi reader. "Left" is "बाहर", which means outside.
- The headlines ask for the weight 800. It shows only where the phone's font has it, until the font slice.
- The look has not been checked on a real phone.
- The photo on the pass is large, and in the dark theme a thin line was seen under it. Both are for a later
  polish slice.
- Anyone who sees the guard's phone can read the purpose on the pass.
- There is no pass number until the backend has one.
