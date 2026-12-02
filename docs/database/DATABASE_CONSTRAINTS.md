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
| `pos_register` | unique (`organization`, `UPPER(code)`) | |
| `pos_registersession` | unique (`organization`, `number`); unique `register` where open; unique `opened_by` where open; checks `opening_float >= 0`, `counted_cash >= 0` | **One open session per till and per cashier** |
| `pos_cashmovement` | check `amount > 0` | |
| `sales_sale` | unique (`organization`, `number`) when numbered; unique (`organization`, `idempotency_key`) when set; checks: a completed sale has a number, a completed sale's `paid_total = total`, amounts `>= 0`, `refunded_total <= total` | **A repeated checkout cannot create a second sale** |
| `sales_saleline` | checks `quantity > 0`, `unit_price >= 0`, `returned_quantity <= quantity`, `refunded_amount <= line_total` | Cannot return more than was sold |
| `sales_salepayment` | checks `amount > 0`, `change = tendered - amount`, `change >= 0`, change only on cash | |
| `sales_salereturn` | unique (`organization`, `number`); unique (`organization`, `idempotency_key`); check `refund_total >= 0` | A repeated refund cannot pay twice |
| `sales_salereturnline` | checks `quantity > 0`, `amount >= 0` | |
| `catalog_product` | unique (`organization`, `slug`) when the slug is set | One web address per product |
| `shop_storesettings` | one per organization; checks `delivery_fee >= 0`, `payment_timeout_minutes >= 5` | |
| `shop_shopaccount` | unique (`organization`, `LOWER(email)`); one account per customer | |
| `shop_onlineorder` | unique (`organization`, `number`); unique (`organization`, `idempotency_key`); checks: amounts `>= 0`, `total = subtotal + delivery_fee`, `0 <= paid_total <= total`, `0 <= refunded_total <= paid_total`, pickup has no delivery fee, a paid order is paid in full | **A repeated checkout cannot create a second order** |
| `shop_onlineorderline` | checks `quantity > 0`, `unit_price >= 0` | |
| `shop_ordernotification` | unique (`order`, `kind`, `channel`) | Each customer message is sent once |
| `payments_onlinepayment` | unique (`provider`, `provider_reference`); unique `order` where `applied_to_order`; checks `amount > 0`, `0 <= refunded_amount <= amount`, an applied payment has succeeded | **At most one payment pays an order** |
| `payments_paymentevent` | unique (`provider`, `event_id`) | **A repeated webhook changes nothing** |
| `payments_paymentrefund` | unique (`organization`, `idempotency_key`); check `amount > 0` | A repeated refund request cannot refund twice |
| `shop_onlineorderline` (Phase 6) | check `0 <= delivered_quantity <= picked_quantity <= base_quantity` | **Partial fulfilment never over-delivers or closes a line early** |
| `shop_ordernotification` (Phase 6) | unique (`order`, `kind`, `channel`, `key`) replaces the Phase 5 rule; `key` names the delivery and its date, slot or attempt | A delivery message is sent once per step |
| `delivery_deliveryzone` | unique (`organization`, `UPPER(code)`); checks fees `>= 0`, `free_over >= 0` | |
| `delivery_vehicle` | unique (`organization`, `UPPER(plate_number)`); check `capacity_kg > 0` | |
| `delivery_driver` | one driver per staff login (`user` one-to-one) | |
| `delivery_picklist` | unique (`organization`, `number`); unique `order` where status is open | **One pick list at a time per order** |
| `delivery_picklistline` | checks `quantity > 0`, `0 <= picked_quantity <= quantity` | |
| `delivery_delivery` | unique (`organization`, `number`); checks: scheduled, out for delivery and delivered need a date, driver and vehicle; delivered needs `delivered_at`; failed needs a reason | |
| `delivery_deliveryline` | unique (`delivery`, `order_line`); checks `quantity > 0`, `0 <= delivered_quantity <= quantity` | |
| `delivery_proofofdelivery` | one per delivery; check: a signature or a photo is present | **No delivery without proof** |
| `accounting_account` | unique (`organization`, `UPPER(code)`) | |
| `accounting_accountmapping` | unique (`organization`, `key`, `effective_from`); rows are only added | A mapping change applies from its date |
| `accounting_fiscalyear` | unique (`organization`, `start_date`); check `end_date > start_date` | |
| `accounting_period` | unique (`organization`, `start_date`); unique (`fiscal_year`, `number`); check `end_date >= start_date` | |
| `accounting_journalentry` | unique (`organization`, `number`) when numbered; **unique (`organization`, `source_type`, `source_id`)** for automatic journals; a posted journal has a number; check `total >= 0`; `reversal_of` one-to-one | **One journal per source event; a journal is reversed at most once** |
| `accounting_journalline` | unique (`entry`, `line_no`); check one side only (`debit > 0, credit = 0` or the opposite) | |
| `accounting_journalentry` and `accounting_journalline` triggers (`0002_journal_integrity`) | a journal cannot be inserted as posted; posting needs ≥ 2 lines, debits = credits > 0, `total` = debits and accounts in the same organization; a posted journal cannot be updated or deleted; lines of a posted journal cannot be inserted, updated or deleted | **Every posted journal balances and is immutable, even from SQL** |
| `accounting_postingevent` | **unique (`organization`, `kind`, `source_id`)** | **A repeated source event records nothing new** |
| `accounting_cashbankaccount` | unique (`organization`, `UPPER(name)`) | |
| `accounting_expense` | unique (`organization`, `number`); check `amount > 0` | |
| `accounting_partnerpayment` | unique (`organization`, `number`); checks `amount > 0`, `0 <= unallocated <= amount`, a supplier payment names a supplier only and a customer receipt a customer only | |
| `accounting_paymentallocation` | unique (`payment`, `reference`); check `amount > 0` | |
| `accounting_bankstatementline` | `matched_line` one-to-one to a journal line; check `amount <> 0` | A ledger line is matched to one statement line at most |
| `customers_customer` (Phase 8 columns) | check `credit_limit >= 0`; check `payment_terms_days <= 365`; a customer on credit hold has a hold reason | Credit settings change only through `set-credit`, which writes a `customers_creditchange` row |
| `customers_customercontact` | unique (`customer`) where `is_primary` | One primary contact per customer |
| `customers_customeraddress` | unique (`customer`) where `is_default` | One default address per customer |
| `orders_quotation` | unique (`organization`, `number`); totals non-negative and `total = subtotal − discount_total`; an approved quotation has an approval time | |
| `orders_quotationline` | unique (`quotation`, `line_no`); check `quantity > 0`, `unit_price >= 0` | |
| `orders_salesorder` | unique (`organization`, `number`); **`quotation` one-to-one**; `credit_override` one-to-one; totals non-negative and `total = subtotal − discount_total`; check `invoiced_total <= total`; a confirmed order has a confirmation time | **A quotation converts once** |
| `orders_salesorderline` | unique (`order`, `line_no`); **`quotation_line` one-to-one**; check `quantity > 0`, `unit_price >= 0`, `invoiced_quantity <= quantity` | **Conversion cannot duplicate a line; invoicing cannot exceed the order** |
| `orders_salesinvoice` | unique (`organization`, `number`); check `total > 0`; check `due_date >= date` | |
| `orders_salesinvoiceline` | unique (`invoice`, `order_line`); check `quantity > 0`; checks `0 <= credited_quantity <= quantity`, `0 <= credited_amount <= line_total` | **A credit note cannot credit more than was invoiced** |
| `orders_salesinvoice` (credit) | check `0 <= credited_total <= total` | |
| `orders_salescreditnote` | unique (`organization`, `number`); check `total > 0` | |
| `orders_salescreditnoteline` | unique (`credit_note`, `invoice_line`); check `quantity > 0`, `amount >= 0`; check disposition is blank when nothing came back, otherwise `pending`, `restocked` or `damaged` | Returned goods are tracked until inspected. |
| `returns_returnpolicy` | one per organization; check `window_days <= 365` | |
| `returns_returnrequest` | unique (`organization`, `number`); check `total > 0`; a rejected request has a reason; a received or refunded request has a receipt time; `refund` one-to-one | A payment refund belongs to one return |
| `returns_returnrequestline` | unique (`request`, `order_line`); check `quantity > 0`, `amount >= 0` | Open requests never ask back more than was handed over (service, under the order row lock) |
| `warranty_warrantypolicy` | unique (`organization`, `code`); check `duration_months` between 1 and 240 | Policies have no update route; a change is a new policy |
| `warranty_warrantyassignment` | check exactly one of `product`, `category`; check `valid_to` is empty or after `valid_from`; unique current (`valid_to` empty) assignment per product and per category | The policy for a sale is the one current on the sale day |
| `warranty_warrantyclaim` | unique (`organization`, `number`); check `quantity > 0`; check exactly one of `sale_line`, `online_line`, `invoice_line` matching `source_type`; check `warranty_ends_on >= purchased_on`; a rejected claim has a reason | Claims never cover more than was sold, and a serial has one open claim (service, under the source line lock) |
| `employees_department`, `employees_leavetype`, `employees_paycomponent` | unique (`organization`, `code`) | |
| `employees_employee` | unique (`organization`, `number`); `user` one-to-one; check `end_date >= hire_date`; an employee who left has an end date | |
| `employees_branchassignment` | check `ends_on` empty or on/after `starts_on`; unique current main branch per employee; unique current assignment per employee and branch | |
| `employees_shift` | check `ends_at > starts_at` | No overlapping shifts per employee (service, under the employee row lock) |
| `employees_attendance` | unique (`employee`, `date`); present needs a check-in; check-out after check-in | Corrections need a reason and are audited |
| `employees_leaverequest` | unique (`organization`, `number`); check `ends_on >= starts_on`, `days > 0`; a rejected request has a reason | No overlapping open or approved leave (service, under the employee row lock) |
| `employees_compensation` | unique (`employee`, `starts_on`); check base `>= 0`, commission rate 0 to 100 | Never edited; cannot start inside an approved payroll month (service) |
| `employees_compensationline` | unique (`compensation`, `component`); check `amount > 0` | |
| `employees_payrollrun` | unique (`organization`, `year`, `month`); check month 1 to 12, day basis 28 to 31; approver differs from preparer; an approved run has an approver | |
| `employees_payslip` | unique (`run`, `employee`); check `net >= 0` and net = base + earnings + commission − deductions − unpaid leave | |
| `sales_salepayment` (Phase 8) | method may be `on_account`; the change rule still allows change on cash only | An on-account sale is checked against credit under a customer row lock |

Money and quantity columns are `NUMERIC`: quantities (18, 4), unit prices and costs (16, 4), conversion factors (18, 6), journal lines (20, 4). Totals are rounded to 2 places half-up in the service layer (`apps/core/decimals.py`).

Foreign keys to organizations, branches, warehouses, roles and users use `PROTECT`, so history is never removed by a cascade.
