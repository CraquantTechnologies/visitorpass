# 0003: PWA update and caching policy

Date: 2026-12-21
Status: accepted

**Decision:** A PWA update waits until the app is closed. The service worker never caches API responses.

**Why:** A reload in the middle of a registration would lose a guard's half-filled form.

**Consequences:** A device that keeps the app open stays on the old version until it is closed, so
the API must keep working with the previous frontend version for a while. API data needs a connection.
