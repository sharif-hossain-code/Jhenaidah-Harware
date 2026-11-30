# Entity relationship diagram (implemented models)

Only models that exist in code are shown. Updated for Phase 2.

## Organization and access (Phase 1)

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

## Catalogue, customers, suppliers and pricing (Phase 2)

```mermaid
erDiagram
    Organization ||--o{ Category : has
    Category |o--o{ Category : "parent"
    Organization ||--o{ Brand : has
    Organization ||--o{ UnitOfMeasure : defines
    Organization ||--o{ Product : sells
    Category |o--o{ Product : groups
    Brand |o--o{ Product : makes
    UnitOfMeasure ||--o{ Product : "base unit"
    Product ||--|{ ProductVariant : "has (SKU)"
    ProductVariant ||--o{ Barcode : "scanned as"
    UnitOfMeasure |o--o{ Barcode : "pack unit"
    Product ||--o{ UnitConversion : "measured in"
    UnitOfMeasure ||--o{ UnitConversion : unit
    Product ||--o{ ProductSpecification : describes
    Product ||--o{ ProductMedia : shows
    Organization ||--o{ Supplier : buys_from
    Supplier ||--o{ SupplierProduct : offers
    ProductVariant ||--o{ SupplierProduct : "supplied as"
    Organization ||--o{ CustomerGroup : has
    CustomerGroup |o--o{ Customer : contains
    Organization ||--o{ PriceList : publishes
    Branch |o--o{ PriceList : "only in"
    CustomerGroup |o--o{ PriceList : "for group"
    Customer |o--o{ PriceList : "for customer"
    PriceList ||--o{ PriceListLine : contains
    ProductVariant ||--o{ PriceListLine : priced
    UnitOfMeasure ||--o{ PriceListLine : "per unit"

    Category { uuid id PK; uuid organization_id FK; uuid parent_id FK "nullable"; string slug }
    Brand { uuid id PK; uuid organization_id FK; string name }
    UnitOfMeasure { uuid id PK; uuid organization_id FK; string code; string dimension; int decimal_places }
    Product { uuid id PK; uuid organization_id FK; uuid base_unit_id FK; uuid category_id FK; uuid brand_id FK; string product_type; bool is_active }
    ProductVariant { uuid id PK; uuid organization_id FK; uuid product_id FK; string sku; json attributes; decimal retail_price; decimal wholesale_price; decimal minimum_price; decimal standard_cost }
    Barcode { uuid id PK; uuid organization_id FK; uuid variant_id FK; string code; uuid unit_id FK "nullable" }
    UnitConversion { uuid id PK; uuid product_id FK; uuid unit_id FK; decimal factor "base units per unit"; bool can_sell; bool can_purchase; bool is_active }
    ProductSpecification { uuid id PK; uuid product_id FK; string name; string value }
    ProductMedia { uuid id PK; uuid product_id FK; string kind; string url }
    Supplier { uuid id PK; uuid organization_id FK; string code; string currency }
    SupplierProduct { uuid id PK; uuid supplier_id FK; uuid variant_id FK; uuid purchase_unit_id FK; decimal purchase_unit_factor; decimal last_cost }
    CustomerGroup { uuid id PK; uuid organization_id FK; string code; string price_type }
    Customer { uuid id PK; uuid organization_id FK; uuid group_id FK; string code; string customer_type; string price_type }
    PriceList { uuid id PK; uuid organization_id FK; string code; string kind; string currency; uuid branch_id FK; uuid customer_group_id FK; uuid customer_id FK; int priority; date valid_from; date valid_to }
    PriceListLine { uuid id PK; uuid price_list_id FK; uuid variant_id FK; uuid unit_id FK; decimal min_quantity; decimal price }
```

Catalogue records are archived, not deleted. Barcodes, specifications, media, supplier references and price list lines can be deleted (each deletion is audited). Unit conversions are never edited or deleted, only deactivated.
