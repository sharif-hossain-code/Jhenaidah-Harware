# Architecture decision records

Each record has context, decision, alternatives, consequences and date. Change an accepted decision only through a new record that supersedes it, with owner approval.

---

## ADR-0001: Modular monolith

- **Date:** 30 November 2026
- **Status:** Accepted (mandated by the product development document, section 6.2)

**Context.** One solo developer, supported by coding agents, is building ERP, POS and storefront features that share products, stock, prices, customers and accounting. Most important operations (a sale that issues stock, takes payment and posts a journal) must be atomic across those areas.

**Decision.** Deploy one Django project. Each business domain is a Django app under `backend/apps/`. Deploy one Next.js app with separate route groups for ERP, POS and storefront.

**Alternatives.** Microservices (rejected: distributed transactions for stock and money, heavy operational load). Separate Next.js apps per experience (deferred: can be split later if build or deploy needs diverge).

**Consequences.** Cross-domain operations can run in one database transaction. Boundaries are enforced by convention (services and selectors per app) rather than network calls, so code review must watch for apps reaching into each other's models.

---

## ADR-0002: PostgreSQL as the transactional source of truth

- **Date:** 30 November 2026
- **Status:** Accepted (product development document, section 8)

**Context.** Stock and money require constraints, row locking and exact decimal arithmetic.

**Decision.** PostgreSQL 16 is the only system of record. Tests run against real PostgreSQL, not SQLite, so constraints and `SELECT ... FOR UPDATE` behave as in production. Redis holds only cache and Celery broker data, which may be lost.

**Alternatives.** SQLite for tests (rejected: different locking and constraint behaviour would hide concurrency bugs).

**Consequences.** Developers need PostgreSQL locally (Docker Compose provides it). CI runs a PostgreSQL service container.

---

## ADR-0003: Phase 0 toolchain and custom user model

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 0 review)

**Context.** The specification requires pinned, stable versions and a custom user model before business migrations.

**Decision.**

- Python 3.13 with **Django 5.2 LTS** (supported until April 2028) instead of Django 6.x, for a longer support window on a business system. DRF 3.18, drf-spectacular 0.30, Celery 5.7.
- **uv** manages Python dependencies, with a committed `uv.lock`.
- **Next.js 16** with React 19, Tailwind CSS 4 and Cache Components (the `create-next-app` defaults for this version). Exact versions are pinned in `package.json` and `package-lock.json`.
- **Custom user model** `accounts.User` (UUID primary key, otherwise Django's `AbstractUser`) is created now. Django cannot switch `AUTH_USER_MODEL` safely after the first migration, so leaving it to Phase 1 would force a database reset or a risky migration. No roles, scoping or login API are included; those remain Phase 1.
- API endpoints deny anonymous access by default (`IsAuthenticated`). Health endpoints opt in to `AllowAny`. The OpenAPI schema and Swagger UI are public only with development settings.

**Alternatives.** Django 6.x (newer, shorter support). pip-tools or Poetry (uv is faster and produces a cross-platform lock file).

**Consequences.** Upgrading Django to 6.x later is a planned, recorded task. Phase 1 builds on `accounts.User` rather than creating it.

---

## ADR-0004: Access model, sessions and the same-origin API proxy

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 1 review)

**Context.** Section 4.2 requires granular permissions, roles that differ per branch, organization/branch/warehouse isolation enforced by the backend, and denial by default.

**Decision.**

- *Permissions* are string keys (`branches.manage`, `inventory.adjust`, …) defined in code in `apps/access/catalog.py` and synced to the database by `manage.py seed_access`, which runs on every start.
- *Roles* belong to an organization and bundle permissions. The twelve roles from section 4.1 are created as editable defaults; administrators can change their permissions or add custom roles.
- *Role assignments* give a user a role in one scope: the whole organization, one branch (which also covers the branch's warehouses), or one warehouse. A database check constraint keeps the scope and its target consistent.
- `apps/access/services.py` is the single place that answers "may this user do X here?". A check with no branch or warehouse needs an organization-wide grant. `is_staff` and `is_superuser` grant nothing through the API.
- List endpoints return only rows in the caller's scope. Rows outside it answer 404, not 403, so IDs cannot be probed. IDs in request bodies resolve only inside the caller's organization.
- *Privilege escalation is blocked*: nobody can grant, through a role or an assignment, a permission they do not hold organization-wide. Nobody can manage a user who holds permissions they lack.
- *Authentication* uses Django sessions (HttpOnly cookie, 12-hour sliding expiry, key rotated at login) with CSRF protection, including on anonymous endpoints (login, password reset). Login and password endpoints are rate-limited through Redis.
- *Same-origin proxy*: the browser calls `/api/v1/...` on the Next.js origin, and a route handler forwards it to Django unchanged. Cookies stay first-party and CORS is not needed. The proxy makes no decisions.

**Alternatives.** JWT in browser storage (rejected: exposed to XSS, and revocation is hard). Django's built-in `auth.Permission` model (rejected: permissions are per model, not per branch, and their names are generated). Direct cross-origin calls with CORS (rejected: they need SameSite=None cookies in production).

**Consequences.** Every new endpoint declares `action_permissions` and narrows its queryset through the `scoped_*` selectors. Native mobile apps (out of scope) would need token authentication later.

---

## ADR-0005: One `organizations` app for organization, branches, warehouses and locations

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 1 review)

**Context.** Section 6.3 lists `organizations`, `branches` and `warehouses` as separate apps. These four models are small, always change together, and reference each other in every query.

**Decision.** Keep them in one app, `apps.organizations`. Users stay in `apps.accounts`, RBAC in `apps.access` and the audit log in `apps.audit`.

**Consequences.** Fewer cross-app imports and migrations. If warehouse logic grows (for example warehouse-specific settings in Phase 3), it can move to its own app with a migration that only changes the state.

---

## ADR-0006: Catalogue, unit conversions and the pricing engine

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 2 review)

**Context.** Section 7 requires variants with unique SKUs, explicit unit conversions that never change historical quantities, and one backend pricing engine covering retail, wholesale, group, customer, branch, quantity-break, promotional and manually overridden prices. Finalized documents must keep their own price snapshot.

**Decision.**

- *Product and variant.* A product is what the customer recognises; a variant is the sellable, stockable item with its own SKU. Products without options have one variant. Stock, barcodes and prices always refer to a variant. Catalogue records are organization-level: reading needs `products.view` in any scope, writing needs an organization-wide grant (`products.create`, `products.update`, `products.archive`, `catalog.manage`).
- *Costs.* Purchase price and standard cost are returned only to users with `products.view_cost`, and cannot be written without it (also in imports).
- *Units.* Each product has one base unit, the unit stock will be counted in. A `UnitConversion` states `1 <unit> = factor × base unit` (factor stored with 6 decimal places). Conversions are never edited or deleted: to change a pack size, deactivate the old conversion and add a new one. Quantities are `Decimal` with 4 places; each unit sets how many decimal places a user may enter (0 for boxes and pieces). `apps.catalog.services` converts and reports whether rounding to 4 places changed the value, so Phase 3 can refuse inexact stock movements. Documents will store the factor they used.
- *Barcode policy.* A barcode is unique within the organization and may name a pack unit, so one scan resolves to exactly one item and unit.
- *Pricing.* `apps.pricing.services.resolve_price` is the only source of prices. Order: a list for the customer, then for the customer's group, then a list of the customer's price type (retail or wholesale; retail for walk-ins), then the variant's reference price; wholesale customers then fall back to retail. Within a step, a branch list beats an organization-wide list, then higher priority, then lower code, so results are deterministic. Lines in the requested unit win over base-unit lines multiplied by the factor; the highest `min_quantity` not above the quantity applies. Validity dates are business-calendar dates (Asia/Qatar), inclusive. Afterwards the cheapest applicable promotion applies if it is lower.
- *Overrides.* A manual price different from the resolved price needs `sales.discount` in the branch; below the variant's minimum price (converted to the sale unit) it also needs `pricing.override_minimum`. Refused overrides answer 403 and write a `pricing.override_rejected` audit event with the resolved, requested and minimum prices.
- *Snapshots.* `resolve_price` returns an immutable `PriceQuote`; `as_snapshot()` gives a JSON-ready copy with every value as a string (price, factor, quantities, list and line ids, currency, date). Sales and quotation lines (Phases 4 and 8) will store this snapshot, so later price or pack-size changes never alter them.
- *Import/export.* CSV and XLSX use one row per SKU. Imports validate every row and save nothing unless all rows are valid; `dry_run` reports without saving. Exports use the list filters and neutralise spreadsheet formulas.

**Alternatives.** Global unit-to-unit conversions (rejected: a box holds 1.44 m² of one tile and 1.08 m² of another). Versioned conversion rows with effective dates (deferred: deactivate-and-replace plus stored factors gives the same guarantee with less machinery). Price rules engine with arbitrary conditions (rejected for now: the ordered list kinds cover section 7.3 and stay explainable to staff).

**Consequences.** Every module that charges money calls `resolve_price` and stores its snapshot. Changing a product's base unit is blocked once conversions or prices exist; Phase 3 will also block it once stock exists. Tax is not modelled yet (Qatar has no VAT today); the snapshot gains a tax field when needed.

## ADR-0007: Stock ledger, weighted average cost and document approvals

- **Date:** 1 December 2026
- **Status:** Proposed (part of Phase 3 review)

**Context.** Section 8 and the Phase 3 criteria require that every stock change is an auditable movement, posted movements are never edited, balances reconcile to movements, concurrent sales and transfers never oversell, partial receipts and transfers work, and stock value can be reproduced from stored data.

**Decision.**

- *Ledger.* `StockMovement` is append-only. Its id (a big integer) is the posting order. The model and queryset refuse save-after-insert, update and delete, and a PostgreSQL trigger (`stock_movement_no_update_delete`) refuses UPDATE and DELETE even from raw SQL. Mistakes are corrected by a reversing movement (`reverse_movement`, allowed once, only for opening-balance and adjustment movements; other documents are corrected by their own counter-document, such as a supplier return).
- *Balances.* `StockBalance` holds one row per location, item and lot, with four buckets: on hand, reserved, quarantine and damaged. Database checks keep every bucket at or above zero and reserved at or below on hand, so negative stock is impossible even if code is wrong. Balances are a cache of the ledger: `reconcile()` and `manage.py check_stock_ledger` rebuild them from movements and report any difference.
- *One posting service.* All documents post through `apps.inventory.services.post_movements`. In one transaction it validates each line (stocked product, at most 4 decimal places, lot and serial rules), creates missing balance rows, then locks the affected balance rows and item cost rows with `SELECT … FOR UPDATE` in id order. Locking in a fixed order prevents deadlocks; locking before checking availability prevents overselling. A shortage answers 409 (`insufficient_stock`).
- *Costing.* Weighted average cost per item across the organization (`VariantCost`: quantity and value). Receipts add their value; issues take quantity × current average, and the last unit out takes whatever value remains, so value never drifts from zero by rounding. Every movement stores its unit cost and value, so valuation is the sum of posted movement values and can be rebuilt. Goods receipts value stock at net price × exchange rate plus a share of freight by line value (the last line takes the remainder). Stock in transit stays out of valuation until received; the transfer stores the cost it left with.
- *Lots and serials.* A product is tracked by none, lot or serial; tracking and base unit cannot change once stock has moved. Serial items move in whole units and each serial has one current location.
- *Documents and approvals.* Transfers (draft → approved → dispatched → partially received → received), adjustments (draft → waiting for approval → posted or rejected), stocktakes (snapshot, count, post the difference), purchase requests, purchase orders, goods receipts, supplier invoices and supplier returns. Each state change is a service in `documents.py` or `apps.purchasing.services` that locks the document row first. The person who created an adjustment, purchase request, large purchase order or supplier invoice with differences cannot approve it (`self_approval`). Purchase orders at or under the organization's approval limit (default 5,000 QAR) are approved on submission.
- *Three-way match.* A supplier invoice line may not bill more than was received, and its price must be within the tolerance (default 2%) of the order price; otherwise it waits for a second person. The same supplier bill number cannot be entered twice.
- *Numbers.* Document numbers (`TRF-`, `ADJ-`, `STK-`, `PR-`, `PO-`, `GRN-`, `SINV-`, `RTN-`) come from a locked per-organization counter, so they are gap-free within a committed transaction and never duplicated.

**Alternatives.** FIFO costing (rejected for now: section 8 asks for weighted average, and FIFO layers add a table per receipt). Balances computed on every read from the ledger (rejected: too slow for POS; the cached balance is checked against the ledger instead). Optimistic locking with retries (rejected: row locks are simpler to reason about and PostgreSQL handles the expected volume). Allowing negative stock with later correction (rejected by the acceptance criteria).

**Consequences.** Sales (Phase 4) and fulfilment (Phase 6) post through `post_movements` and reserve through `reserve()`. Accounting (Phase 7) can read movement values to post inventory journals. Recalculating history after a back-dated receipt is not supported: movements are valued when posted.

## ADR-0008: Sales, POS registers, manager approvals and idempotent checkout

- **Date:** 1 December 2026
- **Status:** Proposed (part of Phase 4 review)

**Context.** Phase 4 asks that a cashier can open a register, scan, sell, take payment and print a receipt; that a sale posts its stock issue exactly once; that split payments add up; that closing a register reconciles cash; that discounts, voids and refunds need permission; and that a repeated checkout request does not create a second sale. Tills lose network connections and cashiers press buttons twice, so retries must be safe.

**Decision.**

- *Two apps.* `apps.pos` holds registers, register sessions, cash paid in and out, and manager approvals. `apps.sales` holds sales, lines, payments and customer returns. Both stay inside the monolith (ADR-0001).
- *Registers and sessions.* A register belongs to a branch and sells from one warehouse of that branch. A session opens with a counted float. The database allows one open session per register and one per user (partial unique indexes). Only the person who opened a session sells on it. It is closed by that person, or by someone with `pos.manage` in the branch. Closing stores expected cash (float + cash taken − cash refunded + paid in − paid out), counted cash and the difference. The cashier sees the expected amount only after counting.
- *Server-side prices.* The till sends items, units, quantities and discount percentages, never prices. `checkout` resolves every line through the pricing engine (ADR-0006), stores the price snapshot on the line, and refuses the sale with 409 `price_changed` when the total differs from the `expected_total` the cashier saw. Pricing runs before the database transaction, so the audit record of a refused override survives.
- *Manager approvals.* A cashier without `sales.discount`, `sales.cancel`, `sales.refund` or `pos.cash_adjustment` can ask a manager to type their username and password at the till (`POST /api/v1/pos/approvals/`). The server checks the password and the manager's permission in the branch, then returns a signed token valid for 5 minutes, bound to the cashier, the permission and the branch, and usable once (a cache nonce). Requests are rate limited like sign-in. Granting, refusing and using approvals are audited, and the approving manager is stored on the sale, return or cash movement.
- *Checkout transaction.* One transaction locks the session, then locks the stock balance rows it needs in id order and allocates from them. Plain items come from the main location first, lot items earliest expiry first, and serial items from where each serial is. It then posts one `SALES_ISSUE` movement per allocation through `post_movements` (ADR-0007), records the payments and numbers the invoice (`INV-<branch code>-000001`). Every line keeps its allocations and issue cost, which returns reuse.
- *Idempotency.* Each checkout and refund carries an idempotency key chosen by the till and kept across retries. A unique index on (organization, key) and a hash of the request make a repeat return the first result with 200, and the same key with a different cart answers 409 `idempotency_key_reused`. A concurrent duplicate that loses the race on the unique index is answered from the winner. The API looks for an existing key before spending an approval token, so a retry after a lost response still works.
- *Payments.* Cash, card and bank transfer; a sale may mix them. The amounts must add up to the total exactly. Only cash can be over-tendered, and its change is stored. Card and transfer payments need a reference (an approval code, never a card number). Customer credit waits for Phase 8.
- *Walk-in customers.* A sale without a customer account is priced at retail. An optional name and phone are printed on the receipt.
- *Suspended sales.* A suspended cart holds no stock, takes no payment and has no number. Resuming completes the same row. Discounts are entered again on resume, so their approval happens at payment. A suspended sale can be voided with `sales.cancel`. A completed sale is never voided: it is corrected by a return.
- *Returns.* A return names the sale and the quantities. Goods come back to the location and lot they left from, into the quarantine bucket, at the cost they were issued at. The refund is the proportional share of the line total, and the last unit returned takes the remainder. Database checks keep returned quantity at or below the sold quantity, and refunds at or below the line and sale totals. A cash refund needs enough cash in the drawer. Returns are taken in the selling branch. Someone with `inventory.approve` then moves each line to stock (`RELEASE`) or to damaged (`DAMAGE`).
- *Hardware.* Barcode scanners are used as keyboards: they type the code and press Enter in the scan field. Receipts are browser pages sized for 80 mm paper and printed with the browser's print dialog. There is no ESC/POS bridge or cash-drawer kick yet. The supervised test with the shop's chosen scanner and printer is the owner's Phase 4 gate.

**Alternatives.** Prices sent by the till and checked afterwards (rejected: section 1.1 keeps business rules on the server). Manager approval by switching the signed-in user (rejected: it ends the cashier's session and loses the cart). Voiding completed sales (rejected: a return keeps the stock and cash trail intact). An ESC/POS print service (deferred until the owner picks a printer; browser printing works with any driver).

**Consequences.** Online orders (Phase 5) reuse the pricing, allocation, idempotency and stock issue rules. They became their own document rather than a `Sale` channel; see ADR-0009. Accounting (Phase 7) can post sales, payments, returns and the cost of goods sold from stored values. Customer credit (Phase 8) adds a payment method and a credit limit check to checkout.

## ADR-0009: Online store, online orders and the payment provider boundary

- **Date:** 1 December 2026
- **Status:** Proposed (part of Phase 5 review)

**Context.** Phase 5 adds a public storefront in English and Arabic, a cart, customer accounts, checkout with delivery or pickup, and online payment. The acceptance criteria say the browser's prices are never trusted, stock is reserved through the same inventory services as the POS, duplicate payment events never duplicate orders or payments, the customer sees accurate order, payment and fulfilment status, and both languages work through checkout. No payment gateway has been chosen yet, and the public pages must not reveal private prices, credit details or stock quantities (section 7.9).

**Decision.**

- *Two apps.* `apps.shop` holds the store settings, shop accounts, carts, online orders and their lines, and customer notifications. `apps.payments` holds payments, provider events and refunds, behind a provider interface. Both stay in the monolith (ADR-0001).
- *One store per deployment.* `StoreSettings` names the organization's pricing branch, the delivery warehouse, the pickup warehouses, a flat delivery fee with an optional free-delivery threshold, whether guests may order and how long an unpaid order holds stock. `STOREFRONT_ORGANIZATION` picks the organization (or the only one with settings). Products opt in with `sell_online` and get a unique web address (`slug`). Serial-tracked and non-stocked products are not sold online yet.
- *Public catalogue.* `/api/v1/shop/…` endpoints take no staff authentication and use the session cookie for the cart and the shop account. They show retail prices from the pricing branch and a stock label (`in_stock`, `low_stock`, `out_of_stock`), never quantities, costs or other customers' prices. A signed-in business account sees its own customer price in the cart, and nowhere public.
- *Shop accounts are not staff users.* A `ShopAccount` has its own email and hashed password, is linked to a `Customer` (created on registration, or an existing business customer), and is kept in the session as `shop_account_id`. Signing in rotates the session key and merges the guest cart. Sign-in and registration are rate limited and failed sign-ins are audited. A staff session gives no shop access and the reverse.
- *Server-side cart and prices.* The cart stores items, units and quantities only. Every read prices it again through the pricing engine (ADR-0006) and checks stock in the warehouse that will fulfil it. The cart response includes the total checkout will charge for the chosen method, and checkout refuses with 409 `price_changed` when that total differs from the `expected_total` the browser showed.
- *Online orders are their own document.* An `OnlineOrder` keeps separate order, payment and fulfilment statuses, because a paid order can still be waiting for pickup and a refunded order may still need its goods back. A POS `Sale` is created and paid at once at a till, so reusing it would have meant nullable sessions, a second payment model and a different life cycle. Orders are numbered `WEB-000001`. Checkout carries an idempotency key and a request hash, as in ADR-0008.
- *Stock is reserved, then issued.* Placing an order allocates stock with the POS allocation rules (`sales.services.allocate_stock`) in the fulfilment warehouse and creates inventory reservations through `inventory.reserve`. Reservations are released when the order is cancelled, expires unpaid or is refunded before handover. Handing a pickup order over consumes the reservations and posts a `SALES_ISSUE` movement with an `online_order` document reference, through `post_movements` (ADR-0007). Delivery dispatch is Phase 6.
- *Expiry.* An unpaid order expires after the store's payment timeout. A Celery beat task sweeps due orders every minute, and paying for an order expires it first if it is due.
- *Payment provider boundary.* A provider implements `create_checkout`, `parse_webhook` (which verifies the signature) and `refund`. The customer pays on the provider's hosted page, so card numbers and CVV never reach the platform (section 7.10). Phase 5 ships a sandbox provider: its test page lives at `/sandbox-pay/<reference>` and its events are signed with HMAC-SHA256 (`t=<timestamp>,v1=<hex>`, five-minute tolerance). Production refuses to start with the sandbox on unless a strong secret is set, and the sandbox is off by default there.
- *Webhooks are stored once.* Each provider event is saved with a unique (provider, event id) before it is applied, in the same transaction, so a repeated delivery changes nothing. At most one payment is marked as the one that paid the order (a partial unique index). A payment that succeeds after the order was paid, cancelled or expired is refunded automatically.
- *Refunds.* Staff with `sales.refund` in the order's branch refund the paying payment with an idempotency key. Refunding before handover cancels the order and releases its stock. After handover the goods must come back first, so the refund is refused until returns of online orders exist.
- *Notifications.* Order placed, paid, ready, cancelled and refunded messages are rendered in the order's language and sent by email from a Celery task after commit. A unique (order, kind, channel) row makes each message go out once. SMS and WhatsApp channels can be added later.
- *Storefront pages.* Next.js routes under `/en` and `/ar`. The Arabic pages are right to left. Product and category pages are rendered on the server with titles, descriptions, language alternates and schema.org product data. `sitemap.xml` and `robots.txt` come from the live catalogue. Cart, checkout, account and order pages are not indexed.
- *Permissions.* Staff see online orders with `sales.view` in the order's branch, prepare and hand them over with `orders.fulfil`, cancel with `sales.cancel` and refund with `sales.refund`. Store settings need `ecommerce.manage` granted organization-wide.

**Alternatives.** Online orders as a `Sale` channel (rejected for the reasons above). Card details collected on our own form (rejected: section 7.10 and PCI scope). Prices sent by the browser and checked afterwards (rejected: section 1.1). Staff `User` rows for customers (rejected: it mixes the staff permission model with public sign-up). A separate storefront service (rejected without need: ADR-0001).

**Consequences.** A real gateway is a new provider class plus its webhook secret; the order and refund flow stay the same. Delivery zones, slots and dispatch (Phase 6) build on the delivery method and the reserved stock. Accounting (Phase 7) posts online payments, refunds and the cost of goods from stored values; no journals are posted yet. Returns of handed-over online orders, serial items online, password reset for shop accounts, wishlists and quotation requests are later work.

## ADR-0010: Fulfilment, delivery and proof of delivery

- **Date:** 1 December 2026
- **Status:** Proposed (part of Phase 6 review)

**Context.** Phase 6 takes paid online delivery orders from the shelf to the customer: picking lists, partial fulfilment, delivery zones and charges, drivers and vehicles, scheduling, dispatch, proof of delivery, failed deliveries and a delivery dashboard. The acceptance criteria say orders are fulfilled from an authorized warehouse, partial fulfilment never closes outstanding lines, delivery status is separate from payment and order status, proof of delivery is stored and access-controlled, and delivery charges are represented correctly in the sale (and later accounting) flow.

**Decision.**

- *A `delivery` app* in the monolith (ADR-0001) holds `DeliveryZone`, `Driver`, `Vehicle`, `PickList` and its lines, `Delivery` and its lines, `DeliveryEvent` (append-only history) and `ProofOfDelivery`.
- *Base units.* Pick list and delivery quantities are in the item's base unit, like the stock ledger. Each order line keeps `picked_quantity` and `delivered_quantity`, with a database check `0 <= delivered <= picked <= base_quantity`.
- *Stock stays reserved until delivered.* The reservations made at checkout (ADR-0009) are kept while goods are picked and on the road, so nothing else can sell them. Confirming a delivery consumes the line's reservations oldest first and posts `SALES_ISSUE` movements with a `delivery` document reference through `post_movements` (ADR-0007). A reservation used in part is consumed and its remainder reserved again at the same location and lot, and the new reservation is added to the line's `allocations`.
- *Picking.* A pick list is built from the active reservations for what is not yet picked (skipping goods that are picked but not yet delivered), so it names the reserved location and lot. One open pick list per order (a partial unique index). Confirming records what was found; a short pick leaves the rest reserved for a later pick list.
- *Deliveries.* A delivery takes picked goods that are not on another open delivery (*ready to ship* = picked − delivered − on open deliveries). Status: planned → scheduled (date, slot, driver and vehicle required, checked by the database) → out for delivery (each dispatch counts an attempt) → delivered (proof required) or failed (reason required). A failed delivery is rescheduled; planned, scheduled and failed deliveries can be cancelled; a delivery on the road cannot. Goods refused at the site or brought back stay picked and reserved for another delivery.
- *Separate statuses.* The order keeps its own order, payment and fulfilment statuses (ADR-0009). Fulfilment becomes `partially_fulfilled` after a part delivery and `fulfilled` (with the order `completed`) only when every line is fully delivered. Payment status is never changed by delivery.
- *Refunds and cancellation.* A refund is refused while a delivery is out (409 `out_for_delivery`) and once anything was delivered (goods must come back as a return first). Refunding or cancelling earlier cancels open pick lists and deliveries and releases the stock.
- *Capacity.* Scheduling locks the vehicle row and refuses when the weight already booked on that vehicle for the date and slot plus this delivery is over its capacity. Weight is the sum of base quantity × the variant's `weight_kg` (items without a weight count as zero). Driver and vehicle must belong to the order's branch.
- *Zones and charges.* With active zones the customer must choose one at checkout. A zone charges its base fee, nothing from its free-delivery subtotal, plus its heavy-load fee above its weight limit. Without zones the store's flat fee applies (ADR-0009). The fee is computed on the server, stored on the order as `delivery_fee` (with the zone and weight), included in `total = subtotal + delivery_fee` (a database check) and paid with the order. Accounting (Phase 7) will post it as delivery income from the stored order.
- *Proof of delivery.* The recipient's name plus a signature (drawn on the screen) or a photo, and optionally the GPS position and accepted quantities. Files must be PNG or JPEG (checked by their first bytes), up to 5 MB, and are saved outside the public media folder (`PRIVATE_MEDIA_ROOT`). They are only streamed by `GET /api/v1/deliveries/<id>/proof/<signature|photo>/` after a permission check, with `Cache-Control: private, no-store`. Customers see the recipient's name and time, never the files.
- *Permissions.* New keys `deliveries.view`, `deliveries.pick`, `deliveries.dispatch`, `deliveries.deliver` and `deliveries.manage`. They are checked in the warehouse that fulfils the order or in the order's branch (a central warehouse may have no branch). An assigned driver with `deliveries.deliver` anywhere may open, dispatch, complete or fail their own deliveries, and sees them under `/erp/my-deliveries`. Zones are store-wide, so changing them needs `deliveries.manage` organization-wide; drivers and vehicles are managed per branch.
- *Customer messages.* Scheduled, out for delivery, delivered and failed messages in the order's language, keyed by delivery and date, slot or attempt so a repeated request sends nothing twice, while a reschedule or a second attempt does send a new one.

**Alternatives.** Issuing stock at picking (rejected: refused or returned goods would need a reversing receipt, and the stock ledger is append-only). One delivery per order only (rejected: partial deliveries are an acceptance criterion). Storing proof files under the public media URL (rejected: proof must be access-controlled). Route optimisation and live GPS tracking (not needed for the first release).

**Consequences.** Delivery charges and the cost of delivered goods are ready for Phase 7 to post from stored values. Returns of delivered goods, delivery for POS or trade sales, serial selection at delivery, route planning and an SMS or WhatsApp channel are later work.


## ADR-0011: Double-entry ledger, the posting outbox and period control

- **Date:** 1 December 2026
- **Status:** Proposed (part of Phase 7 review; the accounting policy needs the accountant's approval)

**Context.** Phase 7 adds the books: chart of accounts, fiscal years and periods, journals, automatic postings from every operational module (till, online orders and deliveries, stock, purchasing), receivables and payables with payment allocation, expenses, a bank reconciliation foundation, period closing and locking, and the financial reports. The acceptance criteria say every posted journal balances, posted journals cannot be edited, reversals keep the audit history, a source event never creates two journals, locked periods refuse postings, and sales, COGS, inventory and payments reconcile with the reports reading only ledger lines.

**Decision.**

- *An `accounting` app* in the monolith (ADR-0001) holds `Account`, `AccountMapping`, `FiscalYear`, `Period`, `JournalEntry`, `JournalLine`, `PostingEvent`, `CashBankAccount`, `Expense`, `PartnerPayment`, `PaymentAllocation` and `BankStatementLine`.
- *Integrity in the database, not only in Python.* Migration `0002_journal_integrity` adds PostgreSQL triggers: a journal is inserted as a draft and becomes posted only if it has at least two lines, debits equal credits and are above zero, the stored total equals the debits and every line's account is in the journal's organization. A posted journal cannot be updated or deleted, and its lines cannot be inserted, updated or deleted (the trigger reads the parent row `FOR SHARE`, so a concurrent post cannot slip a line in). Model `save`/`delete` and a QuerySet `update` guard give clear errors first. A line has either a debit or a credit (check constraint).
- *Reversals, never edits.* A reversing journal swaps each line's sides, links to the original through a one-to-one `reversal_of` (so a journal can be reversed once), and keeps both posted. Manual journals are reversed directly; expenses and payments are *voided*, which posts the reversal; a posted supplier bill that is cancelled posts a reversal.
- *A transactional outbox for automatic postings.* Source services call `accounting.outbox.enqueue(org, kind, source_id, …)` inside their own transaction. The `PostingEvent` row is unique on (organization, kind, source id), so a retried request or a double click records nothing new. After commit (`on_commit(robust=True)`) a Celery task posts pending events, and Celery beat runs the same task every minute as a safety net. A journal is unique on (organization, source type, source id), so even two workers racing on one event produce one journal (the loser gets `already_posted` and marks the event posted). A posting that cannot be made (no open period, a missing mapping) is stored as failed with a code and message; the sale or delivery itself is never rolled back for an accounting reason. Someone with `accounting.post_journal` retries it from **Automatic postings**.
- *Rules read stored documents.* Each event kind has a rule in `accounting/rules.py` that builds lines from the saved document (sale, delivery, movement values, bill), not from the request. Delivery events carry before/after delivered quantities in their payload so revenue uses cumulative rounding and a fully delivered line recognises exactly its total; the delivery fee is recognised with the order's first delivery, on its own account.
- *Mappings, not hard-coded accounts.* Rules ask for a mapping key (sales revenue, inventory, delivery income…). `AccountMapping` rows are dated and only ever added, so a change applies from its date and earlier journals keep their accounts. The starting chart and mappings (`accounting/chart.py`) are illustrative and documented in `docs/accounting/ACCOUNTING_POLICY.md` for the accountant to approve.
- *Control accounts.* Inventory, goods in transit, receivables, payables and goods received not invoiced are control accounts: manual journals cannot post to them, so they stay equal to their sub-ledgers (stock ledger, open items).
- *Ledger precision.* Lines use `numeric(20,4)` so inventory in the ledger equals the stock ledger's 4-decimal values exactly. Money documents (payments, expenses) stay at 2 decimals.
- *Periods.* Open → closed (soft: reopenable; posting into it needs `accounting.lock_period` and an explicit choice) → locked (final). Closing is refused while events or draft journals in the period are unposted; locking needs every earlier period closed. Posting locks the period row, so a close and a post cannot interleave.
- *Open items, not invoices, for AR/AP.* Receivable and payable lines carry the party (customer or supplier), a document reference and a due date. Open items are the sums by (party, reference); ageing, statements and payment allocation are computed from posted lines, so they always agree with the ledger. A payment's allocations are checked against open items under a row lock.
- *Bank reconciliation without touching journals.* A `BankStatementLine` matches one `JournalLine` through a one-to-one link with equal amounts. Matching or unmatching never changes a posted journal.
- *Reports from ledger lines only.* Trial balance, general ledger, profit and loss (with branch as the cost centre), balance sheet (with profit to date), ageing and statements read posted journal lines. Two reconciliation reports compare the ledger with the operations behind it: inventory against the stock ledger (per branch, plus goods in transit) and eight source totals (till sales and payments, refunds, online payments and refunds, delivery charges, COGS, inventory change) against their ledger accounts.
- *Permissions.* Accounting is organization-wide: every endpoint needs its permission with organization scope (`accounting.view`, `accounting.post_journal`, `accounting.record_payment`, `accounting.manage`, `accounting.lock_period`). A branch-scoped grant is not enough. Sensitive actions (post, reverse, close, lock, void, mapping change) are audited.

**Alternatives.** Posting synchronously inside each sale or delivery (rejected: an accounting misconfiguration would stop the till; the outbox keeps operations running and failures visible). Computing reports from source documents (rejected: they would not reconcile to the ledger by construction). Storing open items as separate invoice rows with running balances (rejected for now: sums of ledger lines cannot drift). Allowing posted journals to be edited by privileged users (rejected: the spec requires immutability). A separate accounting service (rejected without need, ADR-0001).

**Consequences.** Every operational module posts through one path with one duplicate rule. The accountant can change accounts and mappings without code. Credit sales (Phase 8) will post receivables through the same open-item model. Not built yet: a cash-flow statement, gross profit by product, an automated year-end close to retained earnings, bank statement file import and automatic matching, and multi-currency revaluation.

## ADR-0012: Quotations, sales orders, credit exposure and the credit check

- **Date:** 1 December 2026
- **Status:** Proposed (part of Phase 8 review)

**Context.** Phase 8 adds trade selling: customer profiles with contacts and addresses, quotations with approval, conversion to sales orders, invoices on account with payment terms, credit limits and holds, statements, purchase history and a communication log with payment reminders. The acceptance criteria say exposure includes outstanding balances and commitments, credit checks are concurrency-safe, overrides need permission, a reason and an audit record, quotations keep their terms and price snapshots, and accepted quotations convert without duplicating or losing lines.

**Decision.**

- *An `orders` app* in the monolith (ADR-0001) holds `Quotation`, `SalesOrder`, `SalesInvoice` (numbers `QT-`, `SO-`, `CI-`), their lines and `CreditOverride`. The `customers` app gains the profile and credit fields, `CustomerContact`, `CustomerAddress`, `CreditChange` and `Communication`.
- *Prices are fixed when the document is made.* Lines are priced by the same resolver as the till (`sales.services.price_lines`) and store the resolved price, the price actually used, the source (customer list, group list, wholesale list, product price…) and a JSON snapshot. Editing a draft quotation reprices it; nothing else does. The list amount is `max(resolved × quantity, line total)`, so the discount is never negative.
- *Approval instead of refusal on quotations.* A salesperson may quote a discount or a price they could not give at the till: the line is marked `needs_approval` and the quotation waits for someone with `sales.approve` in the branch, who must also hold `sales.discount` (and `pricing.override_minimum` for a line below the minimum price). Direct sales orders enforce the rules at once (refused without the permission).
- *Conversion copies, never re-prices.* An accepted, unexpired quotation converts to a draft sales order whose lines copy each quotation line field for field, linked one-to-one (`SalesOrderLine.quotation_line`). The order links to the quotation one-to-one, so a second conversion is refused (`already_converted`, also by the database).
- *Exposure.* Posted receivable balance of the customer in the ledger (invoices less receipts; payments in advance and credit notes count against it) + invoices whose ledger posting has not happened yet (the outbox is asynchronous, ADR-0011) + confirmed and partly invoiced orders' uninvoiced value. Overdue is the sum of open items past their due date.
- *The credit check runs when an order is confirmed.* The service locks the order row, then the customer row (`SELECT … FOR UPDATE`), computes exposure and compares `exposure + order total` with the limit. Two confirmations for the same customer therefore run one after the other, and the second sees the first's commitment; the test confirms three orders in parallel threads and exactly one succeeds. A customer on hold is refused whatever the amount. A refusal is `409` with code `credit_limit_exceeded` or `credit_hold` and the figures in `details.credit`.
- *Overrides.* With `override_reason` and `customers.credit_override` in the order's branch, the order is confirmed, a `CreditOverride` row keeps the limit, exposure and amount at that moment and who approved it, and `credit.overridden` is audited. Without the permission the request is refused and `credit.override_refused` is audited after the transaction rolls back.
- *Credit settings change through one action.* `set-credit` (`customers.credit`, organization-wide) changes limit, terms or hold, requires a reason, writes a `CreditChange` with before and after values and audits `customer.credit_changed`. The ordinary customer edit cannot change them.
- *Invoices post receivables through the outbox.* Invoicing an order (`orders.fulfil` in the branch; partly or all remaining) consumes its stock reservations, posts a `SALES_ISSUE` stock movement (COGS through the existing rule), and enqueues a `sales_invoice` posting event: debit receivables (customer, reference = invoice number, due date = invoice date + the order's payment terms), debit sales discounts, credit sales revenue. The last invoice of a line takes the exact remaining amount, so nothing is lost to rounding. The source reconciliation has a new row, "Sales invoiced on account".
- *Statements and ageing come from the ledger,* through the Phase 7 open-item reports, so they always agree with the books.
- *Reminders.* A daily Celery beat task emails each customer with overdue open items at most once every 7 days (or logs "call the customer" when there is no email address) and records it as an automatic `Communication`. A manual reminder is also possible. The communication log is append-only.

**Alternatives.** Checking credit when the order is created or invoiced (rejected: confirming is when stock is reserved and the business commits). An optimistic check without a lock (rejected: two orders could use the same headroom). A separate invoice table for open items (rejected, as in ADR-0011: sums of ledger lines cannot drift). Re-pricing converted quotations (rejected: the customer accepted those prices).

- *The till sells on account through the same check* (follow-up). An `on_account` payment locks the customer and runs `check_credit` inside the sale's transaction; a manager can approve an override at the till with the existing one-time approval token. The receivable is referenced by the sale number with a due date, so statements, ageing and receipts treat it like an invoice. Exposure also counts till sales on account (less returns credited to the account) whose postings have not reached the ledger.
- *Credit notes* (follow-up) credit an invoice line by line, never more than invoiced; the receivable is credited on the invoice's reference so the open item shrinks. Goods coming back go into quarantine at their issue cost (from the invoice's stock movements), so inventory and COGS reverse exactly, and become sellable only when inspected as at the till (restock or damaged). Exposure subtracts credit notes not yet posted.
- *Quotation PDF* (follow-up) is rendered on the server from the stored quotation with ReportLab (pure Python wheels, no system packages), so the document always matches the record.

**Consequences.** Contractors and trade customers can buy on account, at the counter or by order, with limits that hold under concurrent use, and every exception has a name and a reason. Not built yet: serial-tracked items on orders, delivery of trade orders, closing a partly invoiced order short, emailing quotations.

## ADR-0013: Returns of online orders, inspection before stock is sellable

- **Date:** 2 December 2026
- **Status:** Proposed (part of Phase 9 review)

**Context.** Phase 9 asks for return authorisation and inspection, restock, quarantine and damage dispositions, and refunds, exchanges and credit notes. Its acceptance criteria say refunds cannot exceed the original refundable amount and returned stock is not sellable until its disposition is approved. The till already takes goods back with a manager's approval into quarantine and inspects them (Phase 4). Trade invoices have credit notes (Phase 8 follow-up), and their goods now wait in quarantine too. Online orders could not be returned once handed over: the refund action refused with "take them back as a return first".

**Decision.**

- *A `returns` app* holds `ReturnPolicy` (one per organization: days after hand-over, and whether goods the customer no longer needs are accepted), `ReturnRequest` (`RMA-`) and its lines, each tied to an online order line.
- *Steps and who takes them.*
  - Staff with `sales.create` in the order's branch ask for the return.
  - A manager with `sales.refund` authorises or rejects it, and a rejection needs a reason. The request can be cancelled until the goods come back.
  - Staff with `inventory.receive` in the fulfilling warehouse receive the goods.
  - Staff with `inventory.approve` inspect each line.
  - `sales.refund` refunds.
  - Each step is audited.
- *Eligibility is decided when the customer asks.* The order must be paid and handed over (fully or partly). The request must come within the policy window, counted from the hand-over or the last delivery. "No longer needed" is refused when the policy says so. The policy is copied onto the request (`policy_snapshot`), so a later change does not alter a decision already taken.
- *Quantities.* A line can ask back at most what was handed over less what other open requests ask. Rejected and cancelled requests free their quantity. The value is quantity × the line's price, and the last of a line takes exactly what is left of the delivered value.
- *Received goods go into quarantine* at the cost they left with, matched newest first to the order's sales issues and skipping goods already taken back. Inspection moves them to on-hand ("back to stock") or damaged. Both are bucket moves, so the value stays in inventory.
- *Refund.* The refund is allowed only when every line has been inspected. It is never more than the order's paid total less what was already refunded. The request then becomes `refunded` and an `online_return` posting event is enqueued: debit sales returns, credit the customer's receivable on the order's reference. The payment provider is then asked for exactly that amount (`request_refund(returned_amount=…)`), and the existing `online_refund` rule pays it out of gateway clearing. If the provider refuses, the same action tries again with a new idempotency key. The source reconciliation has a new row, "Online returns taken back".
- *Exchanges* are a return plus a new sale, at the till or online. No separate document is needed, because each half already has its own stock and money rules.

**Alternatives considered.**

- *One return document for till, invoice and online returns.* Rejected for now: the till refund is paid on the spot from the drawer, and a credit note has no money movement at all. Each already enforces its own limit.
- *Refunding when the goods are received, before inspection.* Rejected: the acceptance criteria tie sellable stock to an approved disposition, and the business wants the refund decided after the goods are seen.

**Consequences.** Online customers can return goods within a stated window, and returned goods never reach sellable stock without an inspection. The books reverse the sale before money leaves. Not built yet: customers asking for a return themselves on the storefront, returning goods to the supplier straight from quarantine (a supplier return still starts from on-hand or damaged stock), and partial refunds of a received line.

## ADR-0014: Warranty policies fixed once written, claims tied to the original sale

- **Date:** 2 December 2026
- **Status:** Proposed (part of Phase 9 review)

**Context.** Phase 9 asks for warranty policies and claim intake, repair, replacement and rejection workflows, and serial number linkage. Its acceptance criterion says warranty eligibility uses the original sale and the policy snapshot. Goods leave the business three ways: till sales, online orders and trade invoices. Serial-numbered items have been tracked unit by unit since Phase 3.

**Decision.**

- *A `warranty` app* holds `WarrantyPolicy` (a code, a duration of 1 to 240 months and the terms), `WarrantyAssignment` (which policy covers a product or a category, and from when to when), `WarrantyClaim` (`WAR-`) and `ServiceEntry`, an append-only service history of each claim.
- *Policies are never edited.* A different period or different terms is a new policy, and the old one can be archived. So the policy a claim points to always says what was promised.
- *Assignments are dated.* Assigning a policy to a product or category closes the current assignment and opens a new one; assigning "no policy" ends cover for later sales. The database allows one current assignment per product and per category. The policy for a sale is the one assigned on the day of sale: the product's own first, then its category, then the parent categories. Later changes do not touch goods already sold.
- *Eligibility is worked out from the original sale.* Staff look a sale up by its number (`INV-…`, an online order or a trade invoice) in branches they may see. Cover runs from the sale date (for online orders, the hand-over date) for the policy's months. The claim copies the policy (`policy_snapshot`), the purchase date and the end of cover, and refuses goods without a policy (`no_warranty`) or past their cover (`out_of_warranty`).
- *Claims never cover more than was sold.* A line can be claimed for at most what was sold, less goods already returned or credited and less open claims. Rejected claims free their quantity.
- *Serial-numbered items are claimed by serial.* The serial must be one sold on that line (`serial_not_sold`), one unit per claim, and a serial can have only one open claim.
- *Steps and who takes them.* Staff with `warranty.claim` take a claim in and inspect it (a note is required). Someone with `warranty.approve` decides: repair, replace or reject, and a rejection needs a reason. `warranty.claim` completes it. `warranty.policy`, organization-wide, creates, archives and assigns policies. Every step is audited and written to the service history.
- *A replacement is a stock issue.* Completing a replacement issues another unit from a warehouse the user may see (by serial for serial-numbered items), as a `sales_issue` movement on document `warranty_claim`, at its average cost. The existing stock rule posts it to cost of goods sold. The faulty unit is not brought back into stock by the claim; if it should be, it goes through a stock adjustment or a supplier return.

**Alternatives considered.**

- *Editable policies with a snapshot only on the claim.* Rejected: coverage lookups before a claim exists would then show today's terms, not those of the sale day.
- *A warranty expense account for replacements.* Left to the accountant: posting to cost of goods sold keeps the stock and the ledger reconciled without a new mapping. The accountant can ask for a separate account later.

**Consequences.** A cashier can say at the counter whether an item is covered and until when, and the claim keeps the promise made on the sale day. Not built yet: charging for repairs outside cover, sending items to the supplier or manufacturer under their warranty, and claims by customers themselves on the storefront.

## ADR-0015: Employee records, attendance, leave and payroll records

- **Date:** 2 December 2026
- **Status:** Proposed (part of Phase 9 review)

**Context.** Phase 9 asks for employee records and branch assignments; shifts, attendance and leave; and configurable payroll records and commissions "where approved". Its acceptance criteria say employee data is restricted by role and payroll is not represented as legally compliant unless separately validated. Section 1.1 forbids claiming Qatar payroll or WPS compliance, and section 2 leaves full statutory payroll out of scope until Qatar-specific requirements are confirmed.

**Decision.**

- *One `employees` app* holds employee records, shifts, attendance, leave and payroll records. They share one person record and one set of permissions, so separate apps would only add cross-app imports.
- *Employees* have a number (`EMP-0001`), job title, department and an optional link to a login (used for commission). Branch assignments are dated: moving someone closes the current assignment and opens a new one, and an employee can also work in other branches. The database allows one current main branch per employee.
- *Who sees what.*
  - `employees.view` shows the employees who work today in the user's branches. Branch managers hold it for their branch; HR and accountants hold it organization-wide.
  - Personal details (ID number, nationality, date of birth, bank account, emergency contact) appear only for `employees.manage`, which is organization-wide (HR).
  - Pay appears only for `payroll.view`, which is organization-wide (accountants and the owner). HR does not see pay.
  - Audit records name the fields that changed, never their values.
- *Shifts and attendance* are kept by each branch with `attendance.manage`. Shifts cannot overlap for one person, and a shift that has started cannot be removed. There is one attendance record per person per day, never for a future day. Recording a day again is a correction: it needs a reason, and the audit keeps the before and after values.
- *Leave.* The branch asks for leave (`attendance.manage`), and HR approves or refuses it with a reason (`employees.manage`). Requests cannot overlap. Approved leave can be cancelled only by HR. Leave types are configurable and marked as paid or unpaid.
- *Pay terms* (`Compensation`) are never edited: a change starts from a date. Each term has a base salary, a commission rate and fixed amounts for configurable components, which are allowances (earnings) or deductions such as an advance repayment. Terms cannot start inside a month whose payroll is approved.
- *Payroll runs* are one per month, worked out by `payroll.manage`:
  - Base pay is pro-rated by calendar days for joiners and leavers.
  - Fixed components are added or taken off.
  - Approved unpaid leave days are deducted at base ÷ the run's day basis (28 to 31, default 30).
  - Commission is the rate × the employee's net sales (`docs/development/KPI_DEFINITIONS.md`).
  - Employees without pay terms are listed as skipped.
  - A draft can be worked out again. `payroll.approve` approves it, and the approver must be someone other than whoever last calculated it (a database check). An approved month cannot change.
- *Not statutory, not posted.* Every payroll response carries `statutory: false` and a disclaimer, and every payroll screen shows it. Runs are records. They make no WPS file and post nothing to the ledger: posting payroll is an accounting policy that the accountant must approve first (section 18.2).

**Alternatives considered.**

- *Editable pay with an audit trail.* Rejected for the same reason as warranty policies: a record must show the terms that applied to a month.
- *Posting approved runs to salaries expense and payroll payable.* Deferred until the accountant approves the accounts and the payment flow.

**Consequences.** Branches run attendance and leave for their people. HR keeps personal records without seeing pay. The accountant prepares monthly pay records that the owner approves. Not built yet: end-of-service gratuity, overtime rules, leave balances and accrual, WPS salary files, payslip PDFs and employee self-service. All of these wait for confirmed Qatar rules.

## ADR-0016: Reports and dashboards read the source records, not a warehouse

- **Date:** 2 December 2026
- **Status:** Proposed (part of Phase 9 review)

**Context.** Phase 9 asks for sales, stock, purchasing, customer and finance dashboards, CSV, XLSX and PDF exports, and a written definition of every figure. Its acceptance criterion is that reports reconcile to the underlying records. Section 16 keeps private prices, cost and credit away from people who may not see them.

**Decision.**

- *One `reporting` app with no tables.* Every report is a query over the operational records (sales, online orders, invoices, stock ledger and balances, purchase records, customer open items, warranty claims). There is no copy of the data to drift from its source, so a report is as current as the records.
- *A registry of reports.* Each report states its title, columns, filters, the permissions it needs and whether it must be granted organization-wide. The list endpoint shows only the reports the user may open.
- *Scope.* Branch figures are limited to `scoped_branches` and stock figures to `scoped_warehouses` for the report's permission, so a branch manager sees their branch only. Cost, margin and stock value also need `products.view_cost`. Customer balances and product profitability need organization-wide grants.
- *Dashboards reuse the report queries.* Each dashboard figure is the total of a report with the same filters, which the tests check, so a dashboard can never disagree with the report behind it.
- *Exports.* CSV goes through the existing export helper (formula-injection guard, `reports.export`, audit). XLSX (openpyxl) and PDF (reportlab) need `reports.export` too and record `report.exported` with the report, format and row count, never the data.
- *Definitions.* `docs/development/KPI_DEFINITIONS.md` says what each figure counts, which date it uses (Qatar business day), what is left out and the known limits.

**Alternatives considered.**

- *A reporting database or nightly summary tables.* Rejected for now: the volumes are small, and summaries add a reconciliation problem of their own. Revisit if reports become slow.
- *Charts from a third-party BI tool.* Rejected: it would need its own copy of the data and its own permissions.

**Consequences.** Reports and dashboards are always consistent with the records and with each other. Reports run against the live database, so the range is limited to two years and defaults to the current month. An online order delivered in parts over two periods has its cost in each period but its revenue when it completes (see the definitions).

## ADR-0017: Production on one Docker Compose host, with checks that fail loudly

- **Date:** 2 December 2026
- **Status:** Proposed (part of Phase 10 review)

**Context.** Phase 10 asks for:

- managed secrets and secure configuration;
- HTTPS and security headers;
- monitoring and alerts;
- job retry policies;
- a demonstrated backup restore;
- a documented rollback.

The business has five branches and an online shop, little in-house IT, and no production host chosen yet.

**Decision.**

- *One host, Docker Compose* (`docker-compose.prod.yml`). The same images as development run behind a Caddy reverse proxy, which obtains certificates automatically.
  - Each part runs as its own service: the API (gunicorn), the worker, exactly one scheduler, the web app and a one-shot `migrate` step.
  - The database and Redis publish no ports.
  - This keeps operation within reach of a small team. A move to managed PostgreSQL or a container platform later changes only the compose file and `DATABASE_URL`.
- *Secrets in one root-only file* (`.env.production`), kept in the password manager, never committed. Production settings refuse to start with a weak secret key, missing allowed hosts or an unprotected sandbox payment provider, rather than run insecurely. `check --deploy` runs in the tests.
- *Headers in two places.* The proxy covers every response (HSTS, nosniff, referrer policy). The web app adds a content security policy, frame denial and a permissions policy in production builds. Django keeps its own headers on the API.
- *Monitoring without new infrastructure.*
  - `ops_check` checks the database, Redis, a scheduler heartbeat, stuck or failed postings, failed emails and the age of the newest backup. Cron runs it every 5 minutes and emails alerts.
  - The same checks are exposed at `/api/v1/health/ops/` behind a bearer token, for any external uptime monitor.
  - Sentry is optional, with request bodies, cookies and user details stripped.
- *Retries.* Scheduled jobs are idempotent and run again on their next tick, and accounting postings retry from the outbox. Customer emails retry three times with backoff before being marked failed (visible to staff and alerted).
- *Backups are logical dumps plus files*, with checksums and a manifest. They are verified by restoring into a scratch database and running `verify_integrity`, not merely by existing. Rollback means redeploying the previous image when a release has no migrations, or restoring the pre-release backup when it has.
- *Go-live tooling.* `create_organization` bootstraps a new database. `import_data` loads customers, suppliers and opening stock, all or nothing and audited. Opening stock uses the existing `opening` movement and its posting rule, so no accounting policy changes.

**Alternatives considered.**

- *Kubernetes or a managed container platform.* Rejected for now: more to operate than the scale needs.
- *Prometheus and Grafana.* Rejected for now: `ops_check`, an uptime monitor and Sentry cover the risks at this size without more services to run.
- *Volume snapshots only.* Rejected: they depend on the host provider, and they cannot be checked for consistency the way a restored dump can.

**Consequences.** One server is a single point of failure, so recovery relies on the
nightly off-site backup: up to 24 hours of data lost and a 4-hour target to recover. To
lose less, back up more often or move to a managed database with point-in-time recovery.
Choosing the host, domain, email provider and payment provider is the owner's decision.

