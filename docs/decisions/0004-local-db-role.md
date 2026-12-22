# 0004: Restricted database role for the application

Date: 2026-12-21
Status: resolved by 0006

**Decision:** The first database slice must create a separate, restricted application role. Tenant
isolation tests must run as that role.

**Why:** The local development database user is a PostgreSQL superuser, which bypasses row-level security.

**Consequences:** Isolation tests run as the current user prove nothing. Until the role exists, no
tenant data work is considered done.
