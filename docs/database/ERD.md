# Entity relationship diagram (implemented models)

Only models that exist in code are shown. Updated for Phase 3.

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

## Inventory (Phase 3)

```mermaid
erDiagram
    Warehouse ||--o{ StockLocation : contains
    ProductVariant ||--o{ Lot : "tracked by"
    ProductVariant ||--o{ SerialNumber : "tracked by"
    StockLocation |o--o{ SerialNumber : "currently at"
    StockLocation ||--o{ StockBalance : holds
    ProductVariant ||--o{ StockBalance : "stocked as"
    Lot |o--o{ StockBalance : "of lot"
    StockLocation ||--o{ StockMovement : "posted at"
    ProductVariant ||--o{ StockMovement : moves
    Lot |o--o{ StockMovement : "of lot"
    StockMovement |o--o| StockMovement : "reversal of"
    ProductVariant ||--o| VariantCost : "average cost"
    StockLocation ||--o{ StockReservation : reserves
    Warehouse ||--o{ ReorderRule : "minimum for"
    Warehouse ||--o{ StockTransfer : "from / to"
    StockTransfer ||--|{ StockTransferLine : lines
    Warehouse ||--o{ StockAdjustment : adjusts
    StockAdjustment ||--|{ StockAdjustmentLine : lines
    Warehouse ||--o{ Stocktake : counts
    Stocktake ||--o{ StocktakeLine : lines
    Organization ||--o{ DocumentSequence : numbers

    StockMovement { bigint id PK "posting order"; uuid warehouse_id FK; uuid location_id FK; uuid variant_id FK; uuid lot_id FK; string movement_type; string bucket; decimal quantity "signed, base unit"; decimal unit_cost; decimal value; string document_type; string document_number; bigint reversal_of_id FK; datetime posted_at }
    StockBalance { bigint id PK; uuid location_id FK; uuid variant_id FK; uuid lot_id FK; decimal on_hand; decimal reserved; decimal quarantine; decimal damaged }
    VariantCost { uuid variant_id PK; decimal quantity; decimal value }
    Lot { uuid id PK; uuid variant_id FK; string lot_number; date expiry_date }
    SerialNumber { uuid id PK; uuid variant_id FK; string serial; string status; uuid location_id FK }
    StockReservation { uuid id PK; uuid location_id FK; uuid variant_id FK; decimal quantity; string status; string reference }
    ReorderRule { uuid id PK; uuid warehouse_id FK; uuid variant_id FK; decimal min_quantity; decimal reorder_quantity }
    StockTransfer { uuid id PK; string number; uuid from_warehouse_id FK; uuid to_warehouse_id FK; string status }
    StockTransferLine { uuid id PK; uuid variant_id FK; uuid from_location_id FK; decimal quantity; decimal dispatched_quantity; decimal received_quantity; decimal unit_cost }
    StockAdjustment { uuid id PK; string number; uuid warehouse_id FK; string reason; string status }
    Stocktake { uuid id PK; string number; uuid warehouse_id FK; uuid location_id FK; string status }
    StocktakeLine { uuid id PK; uuid location_id FK; uuid variant_id FK; decimal expected_quantity; decimal counted_quantity }
    DocumentSequence { uuid id PK; uuid organization_id FK; string prefix; int last_number }
```

## Suppliers and purchasing (Phase 3)

```mermaid
erDiagram
    Supplier ||--o{ SupplierContact : has
    Supplier ||--o{ PurchaseOrder : receives
    Warehouse ||--o{ PurchaseRequest : "requested for"
    PurchaseRequest ||--|{ PurchaseRequestLine : lines
    PurchaseRequest }o--o| PurchaseOrder : "converted to"
    Warehouse ||--o{ PurchaseOrder : "deliver to"
    PurchaseOrder ||--|{ PurchaseOrderLine : lines
    UnitOfMeasure ||--o{ PurchaseOrderLine : "order unit"
    PurchaseOrder ||--o{ GoodsReceipt : "received by"
    GoodsReceipt ||--|{ GoodsReceiptLine : lines
    PurchaseOrderLine ||--o{ GoodsReceiptLine : receives
    PurchaseOrder ||--o{ SupplierInvoice : "billed by"
    SupplierInvoice ||--|{ SupplierInvoiceLine : lines
    PurchaseOrderLine ||--o{ SupplierInvoiceLine : bills
    Supplier ||--o{ SupplierReturn : "returned to"
    SupplierReturn ||--|{ SupplierReturnLine : lines
    Organization ||--o| PurchasingPolicy : "limits"

    PurchasingPolicy { uuid organization_id PK; decimal approval_threshold; decimal price_tolerance_percent }
    PurchaseRequest { uuid id PK; string number; uuid warehouse_id FK; string status; uuid purchase_order_id FK }
    PurchaseOrder { uuid id PK; string number; uuid supplier_id FK; uuid warehouse_id FK; string status; string currency; decimal exchange_rate }
    PurchaseOrderLine { uuid id PK; uuid variant_id FK; uuid unit_id FK; decimal factor; decimal quantity; decimal unit_price; decimal discount_percent; decimal received_quantity; decimal rejected_quantity }
    GoodsReceipt { uuid id PK; string number; uuid purchase_order_id FK; uuid location_id FK; decimal freight }
    GoodsReceiptLine { uuid id PK; uuid order_line_id FK; decimal quantity; decimal rejected_quantity; string rejection_reason; decimal base_quantity; decimal landed_unit_cost; decimal value }
    SupplierInvoice { uuid id PK; string number; uuid supplier_id FK; uuid purchase_order_id FK; string supplier_invoice_number; string status }
    SupplierInvoiceLine { uuid id PK; uuid order_line_id FK; decimal quantity; decimal unit_price }
    SupplierReturn { uuid id PK; string number; uuid supplier_id FK; uuid warehouse_id FK; uuid purchase_order_id FK }
    SupplierReturnLine { uuid id PK; uuid variant_id FK; uuid location_id FK; decimal quantity; decimal value }
    SupplierContact { uuid id PK; uuid supplier_id FK; string name; string role; string email; string phone; bool is_primary }
```

## Point of sale and sales (Phase 4)

```mermaid
erDiagram
    Branch ||--o{ Register : has
    Warehouse ||--o{ Register : "sells from"
    Register ||--o{ RegisterSession : "opened as"
    RegisterSession ||--o{ CashMovement : "paid in / out"
    RegisterSession |o--o{ Sale : "sold on"
    Customer |o--o{ Sale : buys
    Sale ||--|{ SaleLine : lines
    Sale ||--o{ SalePayment : "paid by"
    ProductVariant ||--o{ SaleLine : sells
    UnitOfMeasure ||--o{ SaleLine : "sale unit"
    Sale ||--o{ SaleReturn : "returned by"
    RegisterSession |o--o{ SaleReturn : "refunded on"
    SaleReturn ||--|{ SaleReturnLine : lines
    SaleLine ||--o{ SaleReturnLine : returns

    Register { uuid id PK; uuid branch_id FK; uuid warehouse_id FK; string code; string name; bool is_active }
    RegisterSession { uuid id PK; string number; uuid register_id FK; string status; uuid opened_by_id FK; decimal opening_float; decimal expected_cash; decimal counted_cash; decimal difference }
    CashMovement { uuid id PK; uuid session_id FK; string kind; decimal amount; string reason; uuid approved_by_id FK }
    Sale { uuid id PK; string number; string status; uuid session_id FK; uuid customer_id FK; string price_type; decimal subtotal; decimal discount_total; decimal total; decimal paid_total; decimal change_given; decimal refunded_total; string idempotency_key; uuid discount_approved_by_id FK; date due_date }
    SaleLine { uuid id PK; uuid variant_id FK; uuid unit_id FK; decimal quantity; decimal base_quantity; decimal unit_price; decimal line_total; json price_snapshot; json allocations; decimal cost_value; decimal returned_quantity; decimal refunded_amount }
    SalePayment { uuid id PK; string method; decimal amount; decimal tendered; decimal change; string reference }
    SaleReturn { uuid id PK; string number; uuid sale_id FK; string refund_method; decimal refund_total; string idempotency_key; uuid approved_by_id FK }
    SaleReturnLine { uuid id PK; uuid sale_line_id FK; decimal quantity; decimal amount; json allocations; string disposition }
```

A sale's stock issue is ordinary `SALES_ISSUE` stock movements whose document is the sale. Returns post `CUSTOMER_RETURN` movements into quarantine, and inspection posts `RELEASE` or `DAMAGE`.

## Online store and payments (Phase 5)

```mermaid
erDiagram
    Organization ||--o| StoreSettings : "sells online with"
    Branch ||--o{ StoreSettings : "prices for"
    Warehouse |o--o{ StoreSettings : "delivers from / pickup at"
    Customer ||--o| ShopAccount : "signs in as"
    ShopAccount |o--o| Cart : keeps
    ShopAccount |o--o{ OnlineOrder : places
    Customer |o--o{ OnlineOrder : "billed to"
    Warehouse ||--o{ OnlineOrder : "fulfils"
    OnlineOrder ||--|{ OnlineOrderLine : lines
    ProductVariant ||--o{ OnlineOrderLine : sells
    OnlineOrder ||--o{ OrderNotification : "tells the customer"
    OnlineOrder ||--o{ OnlinePayment : "paid by"
    OnlinePayment ||--o{ PaymentEvent : "reported by"
    OnlinePayment ||--o{ PaymentRefund : "refunded by"

    StoreSettings { uuid id PK; uuid organization_id FK; bool is_open; uuid pricing_branch_id FK; uuid delivery_warehouse_id FK; decimal delivery_fee; decimal free_delivery_over; bool allow_guest_checkout; int payment_timeout_minutes }
    ShopAccount { uuid id PK; uuid customer_id FK; string email; string password; string preferred_language; bool is_active }
    Cart { uuid id PK; uuid account_id FK; json lines }
    OnlineOrder { uuid id PK; string number; string status; string payment_status; string fulfilment_status; string fulfilment_method; uuid branch_id FK; uuid warehouse_id FK; decimal subtotal; decimal delivery_fee; decimal total; decimal paid_total; decimal refunded_total; string idempotency_key; string access_token; datetime expires_at }
    OnlineOrderLine { uuid id PK; uuid variant_id FK; uuid unit_id FK; decimal quantity; decimal base_quantity; decimal unit_price; decimal line_total; json price_snapshot; json allocations }
    OrderNotification { uuid id PK; string kind; string channel; string recipient; string status }
    OnlinePayment { uuid id PK; string provider; string provider_reference; string status; decimal amount; decimal refunded_amount; bool applied_to_order }
    PaymentEvent { bigint id PK; string provider; string event_id; string event_type; string result; json payload }
    PaymentRefund { uuid id PK; string status; decimal amount; string reason; string idempotency_key; uuid requested_by_id FK }
```

Placing an order creates inventory reservations; each line's `allocations` keeps their ids. Handing a pickup order over consumes them and posts `SALES_ISSUE` movements whose document is the online order. Card details are never stored: the payment provider's page takes them.

Stock movements cannot be updated or deleted (database trigger). Documents are never deleted: they are cancelled, rejected or closed. Document lines cascade only with their own document, which is itself protected.

## Fulfilment and delivery (Phase 6)

```mermaid
erDiagram
    Organization ||--o{ DeliveryZone : "delivers to"
    DeliveryZone |o--o{ OnlineOrder : "charged for"
    Branch ||--o{ Driver : employs
    Branch ||--o{ Vehicle : owns
    User |o--o| Driver : "signs in as"
    OnlineOrder ||--o{ PickList : "picked by"
    PickList ||--|{ PickListLine : lines
    OnlineOrderLine ||--o{ PickListLine : "picked on"
    StockReservation ||--o{ PickListLine : "picked from"
    OnlineOrder ||--o{ Delivery : "delivered by"
    Delivery ||--|{ DeliveryLine : lines
    OnlineOrderLine ||--o{ DeliveryLine : "sent on"
    Driver |o--o{ Delivery : drives
    Vehicle |o--o{ Delivery : carries
    Delivery ||--o{ DeliveryEvent : history
    Delivery ||--o| ProofOfDelivery : "proved by"

    DeliveryZone { uuid id PK; string code; string name; decimal base_fee; decimal free_over; decimal heavy_over_kg; decimal heavy_fee; bool is_active }
    Driver { uuid id PK; uuid branch_id FK; uuid user_id FK; string name; string phone; bool is_active }
    Vehicle { uuid id PK; uuid branch_id FK; string plate_number; string kind; decimal capacity_kg; bool is_active }
    PickList { uuid id PK; string number; uuid order_id FK; uuid warehouse_id FK; string status; datetime picked_at }
    PickListLine { uuid id PK; uuid order_line_id FK; uuid reservation_id FK; uuid location_id FK; uuid lot_id FK; decimal quantity; decimal picked_quantity }
    Delivery { uuid id PK; string number; uuid order_id FK; uuid warehouse_id FK; uuid zone_id FK; string status; date scheduled_date; string slot; uuid driver_id FK; uuid vehicle_id FK; decimal weight_kg; int attempts; string failure_reason }
    DeliveryLine { uuid id PK; uuid order_line_id FK; decimal quantity; decimal delivered_quantity }
    DeliveryEvent { bigint id PK; string status; string note; uuid user_id FK; datetime at }
    ProofOfDelivery { uuid id PK; string recipient_name; file signature; file photo; decimal latitude; decimal longitude; uuid recorded_by_id FK }
```

`OnlineOrder` gains `delivery_zone` and `weight_kg`; `OnlineOrderLine` gains `picked_quantity` and `delivered_quantity` (base units). Confirming a delivery consumes the line's reservations and posts `SALES_ISSUE` movements whose document is the delivery. Proof files live in private storage, never under a public URL.


## Accounting (Phase 7)

```mermaid
erDiagram
    Organization ||--o{ Account : "chart of accounts"
    Account ||--o{ AccountMapping : "mapped by"
    Organization ||--o{ FiscalYear : has
    FiscalYear ||--|{ Period : "12 months"
    Period ||--o{ JournalEntry : contains
    JournalEntry ||--|{ JournalLine : lines
    Account ||--o{ JournalLine : "posted to"
    JournalEntry |o--o| JournalEntry : "reversal of"
    PostingEvent |o--o| JournalEntry : "posted as"
    Account ||--o{ CashBankAccount : "ledger account of"
    CashBankAccount ||--o{ Expense : "paid from"
    CashBankAccount ||--o{ PartnerPayment : "paid from / into"
    PartnerPayment ||--o{ PaymentAllocation : settles
    CashBankAccount ||--o{ BankStatementLine : statement
    BankStatementLine |o--o| JournalLine : "matched to"
    Customer |o--o{ JournalLine : "receivable of"
    Supplier |o--o{ JournalLine : "payable to"
    Branch |o--o{ JournalLine : "cost centre"

    Account { uuid id PK; string code; string name; string name_ar; string type; string category; bool is_control; bool is_active }
    AccountMapping { uuid id PK; string key; uuid account_id FK; date effective_from }
    FiscalYear { uuid id PK; string name; date start_date; date end_date }
    Period { uuid id PK; int number; date start_date; date end_date; string status; datetime closed_at; datetime locked_at }
    JournalEntry { uuid id PK; string number; date date; string kind; string status; string source_type; string source_id; string source_number; string memo; decimal total; uuid reversal_of_id FK }
    JournalLine { bigint id PK; int line_no; uuid account_id FK; decimal debit; decimal credit; uuid branch_id FK; uuid customer_id FK; uuid supplier_id FK; string reference; string party_name; date due_date }
    PostingEvent { bigint id PK; string kind; string source_id; json payload; string status; int attempts; string error_code; date post_on; uuid journal_id FK }
    CashBankAccount { uuid id PK; string name; string kind; uuid account_id FK; uuid branch_id FK; string bank_name; bool is_active }
    Expense { uuid id PK; string number; date date; uuid account_id FK; uuid paid_from_id FK; decimal amount; string status; uuid journal_id FK; uuid void_journal_id FK }
    PartnerPayment { uuid id PK; string number; string direction; uuid supplier_id FK; uuid customer_id FK; decimal amount; decimal unallocated; string status; uuid journal_id FK; uuid void_journal_id FK }
    PaymentAllocation { uuid id PK; string reference; decimal amount }
    BankStatementLine { uuid id PK; date date; string description; decimal amount; bigint matched_line_id FK }
```

Operational modules never write journals. They add a `PostingEvent` in their own transaction; the outbox posts it after commit (ADR-0011). Journal lines use `NUMERIC(20, 4)`. Receivables and payables are not separate invoice tables: open items are the sums of posted receivable or payable lines by party and `reference`.

## Customer accounts, quotations and sales orders (Phase 8)

```mermaid
erDiagram
    Customer ||--o{ CustomerContact : has
    Customer ||--o{ CustomerAddress : has
    Customer ||--o{ CreditChange : "credit history"
    Customer ||--o{ Communication : "communication log"
    CustomerContact |o--o{ Communication : with
    Customer ||--o{ Quotation : quoted
    Quotation ||--|{ QuotationLine : lines
    Quotation |o--o| SalesOrder : "converted to"
    QuotationLine |o--o| SalesOrderLine : "copied to"
    Customer ||--o{ SalesOrder : ordered
    SalesOrder ||--|{ SalesOrderLine : lines
    SalesOrder |o--o| CreditOverride : "confirmed over credit by"
    Customer ||--o{ CreditOverride : overrides
    SalesOrder ||--o{ SalesInvoice : invoiced
    SalesInvoice ||--|{ SalesInvoiceLine : lines
    SalesInvoice ||--o{ SalesCreditNote : "credited by"
    SalesCreditNote ||--|{ SalesCreditNoteLine : lines
    SalesInvoiceLine ||--o{ SalesCreditNoteLine : "credited by"
    SalesOrderLine ||--o{ SalesInvoiceLine : "invoiced by"
    Branch ||--o{ SalesOrder : "sold at"
    Warehouse ||--o{ SalesOrder : "supplied from"

    Customer { uuid id PK; string code; string name; string customer_type; string commercial_registration; string tax_number; int payment_terms_days; decimal credit_limit; bool credit_hold; string credit_hold_reason }
    CustomerContact { uuid id PK; string name; string position; string phone; string email; bool is_primary; bool is_active }
    CustomerAddress { uuid id PK; string label; string kind; string line1; string area; string city; bool is_default; bool is_active }
    CreditChange { uuid id PK; decimal credit_limit_before; decimal credit_limit_after; int terms_before; int terms_after; bool hold_before; bool hold_after; string reason; uuid changed_by_id FK }
    Communication { uuid id PK; string kind; bool outgoing; string subject; string body; datetime occurred_at; date follow_up_on; bool automatic; uuid recorded_by_id FK }
    Quotation { uuid id PK; string number; string status; date valid_until; bool needs_approval; int payment_terms_days; text terms; decimal subtotal; decimal discount_total; decimal total; uuid approved_by_id FK }
    QuotationLine { uuid id PK; int line_no; uuid variant_id FK; uuid unit_id FK; decimal quantity; decimal resolved_unit_price; decimal unit_price; decimal line_total; string price_source; json price_snapshot; bool needs_approval }
    SalesOrder { uuid id PK; string number; string status; uuid quotation_id FK; uuid credit_override_id FK; decimal total; decimal invoiced_total; datetime confirmed_at }
    SalesOrderLine { uuid id PK; int line_no; uuid quotation_line_id FK; decimal quantity; decimal unit_price; decimal line_total; decimal invoiced_quantity; decimal invoiced_amount; json allocations }
    CreditOverride { uuid id PK; decimal credit_limit; decimal exposure; decimal order_amount; bool on_hold; string reason; uuid approved_by_id FK }
    SalesInvoice { uuid id PK; string number; date date; date due_date; decimal subtotal; decimal discount_total; decimal total }
    SalesInvoiceLine { uuid id PK; decimal quantity; decimal base_quantity; decimal unit_price; decimal line_total; decimal credited_quantity; decimal credited_amount }
    SalesCreditNote { uuid id PK; string number; date date; string reason; decimal total }
    SalesCreditNoteLine { uuid id PK; decimal quantity; decimal base_quantity; decimal amount; bool restocked; json allocations; string disposition; uuid disposition_by_id FK; datetime disposition_at }
```

A sales invoice posts its receivable through the accounting outbox (`sales_invoice` event): the receivable line carries the customer, the invoice number as reference and the due date, so statements, ageing and receipts use the Phase 7 open items.

## Returns of online orders (Phase 9)

```mermaid
erDiagram
    Organization ||--o| ReturnPolicy : "return policy"
    OnlineOrder ||--o{ ReturnRequest : "asked back"
    ReturnRequest ||--|{ ReturnRequestLine : lines
    OnlineOrderLine ||--o{ ReturnRequestLine : "returned by"
    ReturnRequest |o--o| PaymentRefund : "refunded by"

    ReturnPolicy { uuid id PK; int window_days; bool allow_change_of_mind }
    ReturnRequest { uuid id PK; string number; string status; string reason; decimal total; json policy_snapshot; uuid decided_by_id FK; datetime received_at; datetime refunded_at; uuid refund_id FK }
    ReturnRequestLine { uuid id PK; decimal quantity; decimal base_quantity; decimal amount; json allocations; string disposition; uuid disposition_by_id FK }
```

Received goods are `customer_return` movements into the quarantine bucket (document type `return_request`); inspection moves them to on-hand or damaged. Refunding enqueues an `online_return` posting event (sales returns against the customer's receivable) before the provider refund.

## Warranty (Phase 9)

```mermaid
erDiagram
    Organization ||--o{ WarrantyPolicy : "policies"
    WarrantyPolicy ||--o{ WarrantyAssignment : "assigned by"
    Product ||--o{ WarrantyAssignment : "covered by"
    Category ||--o{ WarrantyAssignment : "covered by"
    WarrantyPolicy ||--o{ WarrantyClaim : "claimed under"
    SaleLine ||--o{ WarrantyClaim : "till sale"
    OnlineOrderLine ||--o{ WarrantyClaim : "online order"
    SalesInvoiceLine ||--o{ WarrantyClaim : "trade invoice"
    SerialNumber ||--o{ WarrantyClaim : "claimed serial"
    WarrantyClaim ||--|{ ServiceEntry : "service history"

    WarrantyPolicy { uuid id PK; string code; string name; int duration_months; text terms; bool is_active }
    WarrantyAssignment { uuid id PK; uuid policy_id FK "null = no cover"; uuid product_id FK; uuid category_id FK; datetime valid_from; datetime valid_to }
    WarrantyClaim { uuid id PK; string number; uuid branch_id FK; string status; string source_type; string source_number; decimal quantity; date purchased_on; date warranty_ends_on; json policy_snapshot; string decision_reason; uuid replacement_warehouse_id FK; string replacement_serial }
    ServiceEntry { uuid id PK; string action; string status; text note; uuid recorded_by_id FK }
```

A claim points to exactly one of the three sale lines. A replacement is a `sales_issue` movement with document type `warranty_claim`, posted to cost of goods sold by the stock rule. Service entries are only ever added (no update or delete route).

## Employees, attendance, leave and payroll records (Phase 9)

```mermaid
erDiagram
    Employee |o--o| User : "login (commission)"
    Department ||--o{ Employee : staff
    Employee ||--|{ BranchAssignment : "works in"
    Branch ||--o{ BranchAssignment : ""
    Employee ||--o{ Shift : shifts
    Employee ||--o{ Attendance : "one per day"
    Employee ||--o{ LeaveRequest : leave
    LeaveType ||--o{ LeaveRequest : ""
    Employee ||--o{ Compensation : "pay terms from a date"
    Compensation ||--o{ CompensationLine : components
    PayComponent ||--o{ CompensationLine : ""
    PayrollRun ||--o{ Payslip : payslips
    Employee ||--o{ Payslip : ""

    Employee { uuid id PK; string number; string full_name; string job_title; date hire_date; date end_date; string status; string national_id "HR only"; string bank_iban "HR only" }
    BranchAssignment { uuid id PK; bool primary; date starts_on; date ends_on }
    Shift { uuid id PK; datetime starts_at; datetime ends_at }
    Attendance { uuid id PK; date date; string status; datetime check_in; datetime check_out }
    LeaveRequest { uuid id PK; string number; date starts_on; date ends_on; int days; string status }
    Compensation { uuid id PK; date starts_on; decimal base_salary "payroll only"; decimal commission_rate }
    PayrollRun { uuid id PK; string number; int year; int month; int days_basis; string status; decimal total_net; uuid prepared_by_id FK; uuid approved_by_id FK }
    Payslip { uuid id PK; decimal base_pay; decimal earnings; decimal deductions; decimal unpaid_leave; decimal commission; decimal net; json lines }
```

Payroll runs are records only: nothing is posted to the ledger and no WPS file is produced (ADR-0015).

## Reports and dashboards (Phase 9)

The `reporting` app has no tables. Reports and dashboards are queries over the records above (ADR-0016).

## Production readiness (Phase 10)

No new tables. Phase 10 adds operational commands (`create_organization`, `import_data`, `verify_integrity`, `ops_check`, `permission_matrix`) that use the records above.

