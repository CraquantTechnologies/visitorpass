# 0001: Frontend in JavaScript

Date: 2026-12-21
Status: accepted

**Decision:** The frontend is written in JavaScript, not TypeScript.

**Why:** It matches the design doc and the prototype, which use `api.js` and `hi.js`.
Chosen by the owner for speed in a solo Phase 1 build. TypeScript was considered and can be adopted
later if the codebase grows.

**Consequences:** There is no compile-time type checking in the frontend; lint and tests must catch
those mistakes. Revisit if the codebase grows.
