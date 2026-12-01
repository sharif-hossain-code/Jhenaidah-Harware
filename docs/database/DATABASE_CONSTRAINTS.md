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
| `organizations_documentsequence` | unique (`organization`, `prefix`) | One counter per document type; locked when a number is taken |
| `inventory_stockmovement` | trigger `stock_movement_no_update_delete` rejects UPDATE and DELETE; check `quantity <> 0`; unique `reversal_of` | Immutable ledger; a movement can be reversed once |
| `inventory_stockbalance` | unique (`location`, `variant`, `lot`) with `NULLS NOT DISTINCT`; checks `on_hand >= 0`, `reserved >= 0`, `reserved <= on_hand`, `quarantine >= 0`, `damaged >= 0` | **Negative stock is blocked by the database** |
| `inventory_lot` | unique (`variant`, `UPPER(lot_number)`) | |
| `inventory_serialnumber` | unique (`variant`, `UPPER(serial)`); check: an in-stock serial has a location | One unit, one place |
| `inventory_stockreservation` | check `quantity > 0` | |
| `inventory_reorderrule` | unique (`warehouse`, `variant`); check `min_quantity >= 0` | |
| `inventory_stocktransfer` | unique (`organization`, `number`); check `from_warehouse <> to_warehouse` | |
| `inventory_stocktransferline` | checks `quantity > 0`, `received_quantity <= dispatched_quantity` | Cannot receive more than was sent |
| `inventory_stockadjustment`, `inventory_stocktake` | unique (`organization`, `number`) | |
| `inventory_stockadjustmentline` | check `quantity <> 0` | |
| `inventory_stocktakeline` | unique (`stocktake`, `location`, `variant`, `lot`) with `NULLS NOT DISTINCT` | |
| `purchasing_purchaserequest`, `purchasing_purchaseorder`, `purchasing_goodsreceipt`, `purchasing_supplierinvoice`, `purchasing_supplierreturn` | unique (`organization`, `number`) | |
| `purchasing_purchaseorder` | check `exchange_rate > 0` | |
| `purchasing_purchaseorderline` | checks `quantity > 0`, `unit_price >= 0`, `0 <= discount_percent <= 100`, `received_quantity <= quantity`, received and rejected `>= 0` | **No over-receipt** |
| `purchasing_goodsreceipt` | check `freight >= 0` | |
| `purchasing_goodsreceiptline` | check: accepted and rejected `>= 0` and not both zero | |
| `purchasing_supplierinvoice` | unique (`supplier`, `UPPER(supplier_invoice_number)`) unless cancelled | The same supplier bill cannot be entered twice |
| `purchasing_supplierinvoiceline`, `purchasing_supplierreturnline`, `purchasing_purchaserequestline` | checks `quantity > 0` (and `unit_price >= 0` on invoice lines) | |

Money and quantity columns are `NUMERIC`: quantities (18, 4), unit prices and costs (16, 4), conversion factors (18, 6). Totals are rounded to 2 places half-up in the service layer (`apps/core/decimals.py`).

Foreign keys to organizations, branches, warehouses, roles and users use `PROTECT`, so history is never removed by a cascade.
