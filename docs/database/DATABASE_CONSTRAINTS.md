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
| `catalog_category` | unique (`organization`, `slug`) | Stable category addresses |
| `catalog_brand` | unique (`organization`, `LOWER(name)`) | |
| `catalog_unitofmeasure` | unique (`organization`, `LOWER(code)`); check `decimal_places <= 4` | Quantities are stored with 4 places |
| `catalog_productvariant` | unique (`organization`, `UPPER(sku)`) | Section 8: SKU unique per organization, case-insensitive |
| `catalog_productvariant` | check `retail_price >= 0` | |
| `catalog_barcode` | unique (`organization`, `code`) | **Barcode policy:** a barcode is unique within the organization, so a scan resolves to exactly one item and unit. Codes are case-sensitive as scanned. |
| `catalog_unitconversion` | check `factor > 0`; unique (`product`, `unit`) where `is_active` | One active conversion per unit; old ones stay for history |
| `customers_customergroup`, `customers_customer` | unique (`organization`, `UPPER(code)`) | |
| `suppliers_supplier` | unique (`organization`, `UPPER(code)`) | |
| `suppliers_supplierproduct` | unique (`supplier`, `variant`) | One reference per supplier and item |
| `pricing_pricelist` | unique (`organization`, `UPPER(code)`) | |
| `pricing_pricelist` | check `valid_to >= valid_from` | |
| `pricing_pricelist` | check: `customer` lists name only a customer, `customer_group` lists only a group, `retail`/`wholesale` lists neither, promotions optionally a group | The target always matches the kind |
| `pricing_pricelistline` | unique (`price_list`, `variant`, `unit`, `min_quantity`); checks `price >= 0`, `min_quantity >= 0` | One price per quantity break |

Money and quantity columns are `NUMERIC`: quantities (18, 4), unit prices and costs (16, 4), conversion factors (18, 6). Totals are rounded to 2 places half-up in the service layer (`apps/core/decimals.py`).

Foreign keys to organizations, branches, warehouses, roles and users use `PROTECT`, so history is never removed by a cascade.
