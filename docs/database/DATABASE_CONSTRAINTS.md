# Database constraints (implemented)

| Table | Constraint | Purpose |
|---|---|---|
| `organizations_organization` | unique `slug` | Stable identifier |
| `organizations_branch` | unique (`organization`, `UPPER(code)`) | Branch codes unique per organization, case-insensitive |
| `organizations_warehouse` | unique (`organization`, `UPPER(code)`) | Warehouse codes unique per organization |
| `organizations_stocklocation` | unique (`warehouse`, `UPPER(code)`) | Section 8: warehouse + location code |
| `accounts_user` | unique `username`; unique `LOWER(email)` where email is not empty | One account per email (password reset) |
| `access_role` | unique (`organization`, `name`) | |
| `access_roleassignment` | check: scope type matches exactly one target (none / branch / warehouse) | No ambiguous scopes |
| `access_roleassignment` | unique (`user`, `role`, `scope_type`, `branch`, `warehouse`) with `NULLS NOT DISTINCT` | No duplicate grants |
| `audit_auditevent` | trigger `audit_event_no_update_delete` rejects UPDATE and DELETE | Append-only audit trail, even from raw SQL |

Foreign keys to organizations, branches, warehouses, roles and users use `PROTECT`, so history is never removed by a cascade.
