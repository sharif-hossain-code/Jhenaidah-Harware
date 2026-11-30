# Entity relationship diagram (implemented models)

Only models that exist in code are shown. Updated for Phase 1.

```mermaid
erDiagram
    Organization ||--o{ Branch : has
    Organization ||--o{ Warehouse : has
    Branch |o--o{ Warehouse : "owns (optional)"
    Warehouse ||--o{ StockLocation : contains
    Organization ||--o{ User : employs
    Organization ||--o{ Role : defines
    Role }o--o{ Permission : grants
    User ||--o{ RoleAssignment : holds
    Role ||--o{ RoleAssignment : "assigned via"
    Branch |o--o{ RoleAssignment : "scope (branch)"
    Warehouse |o--o{ RoleAssignment : "scope (warehouse)"
    Organization |o--o{ AuditEvent : records
    User |o--o{ AuditEvent : "acted"

    Organization { uuid id PK; string slug UK; string currency; string time_zone }
    Branch { uuid id PK; uuid organization_id FK; string code; bool is_active }
    Warehouse { uuid id PK; uuid organization_id FK; uuid branch_id FK "nullable"; string code }
    StockLocation { uuid id PK; uuid warehouse_id FK; string code }
    User { uuid id PK; uuid organization_id FK "nullable"; string username UK; string email }
    Permission { string code PK; string module }
    Role { uuid id PK; uuid organization_id FK; string name; bool is_system }
    RoleAssignment { uuid id PK; uuid user_id FK; uuid role_id FK; string scope_type; uuid branch_id FK; uuid warehouse_id FK }
    AuditEvent { uuid id PK; datetime occurred_at; string action; uuid actor_id FK; string entity_type; string entity_id; string request_id; json metadata }
```

Deletion policy: organizations, branches, warehouses, locations, roles and users are archived (`is_active=false`) or protected (`on_delete=PROTECT`), never cascaded. Audit events cannot be updated or deleted. Role assignments can be removed; each removal is audited.
