# 0005: One long-lived branch per environment

Date: 2026-12-23
Status: accepted

**Decision:** Three long-lived branches map to environments: `dev` (development), `qa` (testing and demos), `main` (production). Work branches start from `dev`, are
named by slice or fix (for example `slice-1-database`), merge into `dev` by pull request, then are deleted. Promotion goes one way only: `dev` to `qa` to `main`, by
merge or pull request. Nobody commits directly to `dev`, `qa` or `main`. A hotfix branches from `main`, merges to `main`, and is merged back into `qa` and `dev` the same
day. Environment differences live in environment variables and Key Vault, never in branch-specific code. Until a team needs it, the dev environment is the developer's
local setup; Azure hosts QA and Production only. A shared Azure dev environment is added later when needed. Every release on `main` gets a version tag (`v0.1.0`).

**Why:** The owner chose a branch per environment.

**Consequences:** More merges to keep in sync, so promotion must always be a merge, never a manual copy.
