# Product Development Document
## Jhenaidah Building Materials & Hardware Platform

**Document type:** Product Requirements, System Architecture, Implementation Roadmap and AI Coding-Agent Guide  
**Version:** 1.0  
**Date:** 30 November 2026  
**Target market:** Qatar  
**Business model:** Multi-branch, multi-warehouse, retail, wholesale and e-commerce  
**Development model:** Solo developer supported by Codex / Claude Code and other AI coding agents  
**Architecture:** Modular monolith, API-first  
**Status:** Baseline specification. Changes must be recorded as architecture or product decisions.

---

# 1. Purpose and how to use this document

This document is the primary source of truth for planning, implementing, testing and operating the platform. It is written for both human developers and coding agents.

The platform must be developed incrementally. Do not attempt to generate the entire system in one pass. Complete each phase, run its acceptance tests, update the project documentation and obtain approval before starting the next phase.

## 1.1 Instructions for Codex / Claude Code

At the start of every task:

1. Read this document completely when beginning a new session, then read the relevant sections again before each task.
2. Read `AGENTS.md` or the equivalent repository instruction file, `README.md`, current implementation status and relevant architecture decision records.
3. Inspect the repository before changing files. Do not assume it is empty or that a suggested structure already exists.
4. Identify the exact phase, feature, dependencies and acceptance criteria being implemented.
5. Write a short plan before making changes.
6. Identify data migration, authorization, audit, accounting and inventory implications.
7. Implement only the approved task. Do not silently expand scope.
8. Add or update automated tests with the implementation.
9. Run the relevant tests, linting, type checks and migrations. Report commands and actual outcomes.
10. Update documentation and `docs/development/IMPLEMENTATION_STATUS.md`.

Never:
- Claim a test passed unless it was executed successfully.
- Use hard-coded fake success responses in place of real business logic.
- put business rules only in the frontend.
- bypass permissions because a screen is hidden.
- mutate posted accounting entries or historical stock movements.
- use floating-point types for money or stock quantities.
- introduce microservices, Kubernetes, Kafka or other unnecessary infrastructure without an approved architecture decision.
- overwrite or refactor unrelated working code.
- commit secrets, credentials, private keys or production data.
- mark a phase complete while acceptance criteria remain unmet.

When requirements conflict, stop and document the conflict. Prefer data integrity, security and traceability over implementation convenience.

## 1.2 Required working method

Use small, reviewable increments:

`Plan → Implement → Test → Review → Document → Demonstrate → Approve`

Each feature should be delivered as a vertical slice where practical: database, service logic, API, permissions, UI, tests and documentation.

---

# 2. Product vision and objectives

Build one integrated business platform for a Qatar-based hardware and building materials company. It must support physical stores, warehouses, wholesale accounts, contractors and an online store using one authoritative backend.

The platform should replace disconnected spreadsheets and standalone tools with a consistent operating system for:

- Product and catalogue management
- Retail and wholesale pricing
- Multi-branch and multi-warehouse inventory
- Supplier purchasing and goods receiving
- Point of sale (POS)
- E-commerce and online orders
- Quotations and project sales
- Payments, refunds and customer credit
- Double-entry accounting
- Delivery and fulfilment
- Returns, repairs and warranties
- Customer and supplier management
- Employee and operational records
- Reporting and management dashboards

## 2.1 Product principles

1. **One source of truth:** POS, website, ERP and reports use the same business records.
2. **Inventory integrity:** every quantity change has a traceable movement.
3. **Financial integrity:** every posted accounting journal balances and is immutable.
4. **Secure by default:** permissions and organization/branch boundaries are enforced by the backend.
5. **Auditable operations:** important actions record who did what, when and why.
6. **Practical usability:** workflows should be fast for cashiers, warehouse staff and managers.
7. **Localization-ready:** English and Arabic, including RTL layouts, with Qatar settings.
8. **Incremental delivery:** the first release should be operationally useful without requiring every advanced module.

## 2.2 Success measures

The product should ultimately support:
- Accurate on-hand, reserved and available stock by warehouse.
- A POS sale that updates stock, payments, invoice, customer history and accounting consistently.
- Online orders and physical sales competing for the same available inventory without overselling.
- Purchase orders and partial goods receipts with traceable supplier costs.
- Retail, wholesale and customer-specific pricing from one pricing engine.
- Reliable cash register opening, closing and reconciliation.
- Financial reports derived from posted accounting entries.
- Branch-level access restrictions and a complete audit trail.
- A responsive bilingual storefront and operational ERP interface.

---

# 3. Scope

## 3.1 In scope

- One organization initially, designed to support multiple organizations if required later.
- Multiple branches and warehouses.
- Retail, wholesale, contractor and corporate customers.
- Physical POS and e-commerce sales.
- Product variants, SKUs, barcodes, images, documents and specifications.
- Multiple units of measure and controlled conversions.
- Supplier management, purchase orders, receiving and supplier returns.
- Inventory ledger, reservations, transfers, adjustments and stocktakes.
- Quotations, sales orders, invoices, receipts, payments and refunds.
- Configurable tax and accounting settings.
- Double-entry general ledger and core financial reports.
- Delivery management.
- Returns and warranty claims.
- Employee records and operational attendance records.
- English and Arabic interfaces.
- Audit logs, security controls, automated tests, backups and deployment documentation.

## 3.2 Out of scope for the initial release

These may be considered after the core platform is stable:
- Microservices architecture.
- Kubernetes.
- AI demand forecasting and automated purchasing.
- Advanced loyalty and rewards.
- Marketplace / third-party seller functionality.
- Full offline-first POS synchronization.
- Complex manufacturing, bills of materials and production planning.
- Full statutory payroll processing until Qatar-specific requirements are confirmed.
- Native iOS and Android applications.
- Advanced route optimization and live GPS fleet tracking.

Do not build out-of-scope functionality unless the product owner approves it.

---

# 4. Users, roles and permissions

## 4.1 User groups

| User | Main activities |
|---|---|
| Super Admin | Platform configuration and unrestricted administration |
| Business Owner | Business overview, approvals, finance and reporting |
| General Manager | Cross-branch operations and approvals |
| Branch Manager | Branch sales, staff, stock and branch reports |
| Inventory Manager | Stock visibility, adjustments, transfers and stocktakes |
| Warehouse Supervisor | Receiving, picking, dispatch and stock movement |
| Procurement Officer | Suppliers, purchase requests and purchase orders |
| Accountant | Journals, payments, receivables, payables and reports |
| Cashier | POS, register sessions, receipts and permitted refunds |
| Salesperson | Quotations, customer accounts and sales |
| HR Manager | Employee records, attendance and leave records |
| Delivery Staff | Assigned deliveries and proof of delivery |
| Customer | Storefront, orders, quotations, returns and warranty requests |

## 4.2 Authorization model

Implement role-based access control (RBAC) with granular permissions. Users may have different roles in different branches.

Example permission keys:
- `products.view`, `products.create`, `products.update`, `products.archive`
- `inventory.view`, `inventory.receive`, `inventory.adjust`, `inventory.transfer`
- `purchasing.create`, `purchasing.approve`, `purchasing.receive`
- `sales.create`, `sales.discount`, `sales.cancel`, `sales.refund`
- `pos.open_register`, `pos.close_register`, `pos.cash_adjustment`
- `accounting.view`, `accounting.post_journal`, `accounting.lock_period`
- `employees.view`, `employees.manage`
- `reports.view`, `reports.export`

Requirements:
- Enforce permissions on every protected backend endpoint and service operation.
- Scope all queries by the user's organization and authorized branches/warehouses.
- Never trust an organization, branch, warehouse, customer or employee ID supplied by the browser without authorization checks.
- Deny access by default.
- Record sensitive actions in the audit log.
- Test both permitted and denied access paths.

---

# 5. Qatar localization and business configuration

Initial defaults:
- Currency: QAR.
- Country: Qatar.
- Time zone: `Asia/Qatar`.
- Default language: English.
- Additional language: Arabic.
- Date display: `DD/MM/YYYY`.
- Phone display: Qatar country code `+974`.

Localization rules:
- Store timestamps in UTC and convert to the configured local timezone for display.
- Store currency as an explicit ISO currency code with each monetary transaction.
- Use configurable, effective-dated tax rules. Do not hard-code a tax rate or assume a tax regime.
- Support Arabic names and descriptions and proper RTL layout.
- Keep legal invoice numbering, invoice wording, retention and tax requirements configurable and subject to local professional verification.
- Do not claim Qatar tax, consumer protection, payroll or WPS compliance unless the relevant rules have been confirmed and implemented.

---

# 6. Technical architecture

## 6.1 Required stack

### Frontend
- Next.js App Router
- React
- TypeScript
- Tailwind CSS
- shadcn/ui
- React Hook Form
- Zod
- TanStack Query
- TanStack Table
- Recharts
- Vitest and React Testing Library
- Playwright for end-to-end tests

### Backend
- Python
- Django
- Django REST Framework
- PostgreSQL
- Redis
- Celery
- drf-spectacular for OpenAPI
- pytest and pytest-django

### Infrastructure
- Docker and Docker Compose
- Nginx or a managed reverse proxy
- GitHub Actions
- S3-compatible object storage
- Managed PostgreSQL for production
- Automated backups and structured logging

Use stable compatible versions and pin dependencies. Record upgrades and major dependency choices.

## 6.2 Architecture style

Use a **modular monolith**. Deploy one Django application with clearly separated domain apps. Use one Next.js application with separate ERP, POS and storefront route groups unless a later approved decision requires separate deployables.

Do not create microservices in the initial product.

### Logical architecture

```mermaid
flowchart TB
    User[Staff / Managers / Customers]
    ERP[ERP Web Interface]
    POS[POS Interface]
    Store[Public E-commerce Store]
    API[Django REST API]
    Auth[Identity and RBAC]
    Core[Business Domain Services]
    DB[(PostgreSQL)]
    Redis[(Redis)]
    Worker[Celery Workers]
    Storage[(Object Storage)]
    Gateway[Payment Provider]
    Devices[Scanner / Receipt Printer / Cash Drawer]

    User --> ERP
    User --> POS
    User --> Store
    ERP --> API
    POS --> API
    Store --> API
    API --> Auth
    API --> Core
    Core --> DB
    API --> Redis
    Redis --> Worker
    Worker --> DB
    API --> Storage
    API <--> Gateway
    POS <--> Devices
```

## 6.3 Backend domain applications

Create Django apps as the project grows. Avoid empty placeholder apps unless needed by the current phase.

- `accounts`
- `organizations`
- `branches`
- `warehouses`
- `catalog`
- `pricing`
- `inventory`
- `suppliers`
- `purchasing`
- `customers`
- `crm`
- `sales`
- `pos`
- `ecommerce`
- `orders`
- `payments`
- `delivery`
- `returns`
- `warranty`
- `accounting`
- `employees`
- `attendance`
- `payroll`
- `reporting`
- `notifications`
- `audit`

Within each app, use appropriate models, serializers, views, URLs, permissions, services, selectors and tests. Keep views thin. Put business operations in services and read/query logic in selectors or query services.

## 6.4 Suggested repository layout

```text
project-root/
├── AGENTS.md
├── README.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── docker-compose.prod.yml
├── Makefile
├── backend/
│   ├── Dockerfile
│   ├── manage.py
│   ├── pyproject.toml
│   ├── config/
│   │   ├── settings/
│   │   ├── urls.py
│   │   ├── asgi.py
│   │   └── wsgi.py
│   ├── apps/
│   └── tests/
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   ├── next.config.ts
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   ├── features/
│   │   ├── hooks/
│   │   ├── lib/
│   │   ├── services/
│   │   ├── types/
│   │   └── i18n/
│   └── tests/
├── infra/
│   ├── nginx/
│   └── scripts/
└── docs/
    ├── requirements/
    ├── architecture/
    ├── database/
    ├── api/
    ├── design/
    ├── development/
    └── operations/
```

Adapt this structure to the repository if a sound structure already exists. Do not reorganize everything merely to match this example.

---

# 7. Core domain requirements

## 7.1 Product catalogue

Support:
- Products and variants.
- Categories and subcategories.
- Brands.
- SKU and barcode records.
- English and Arabic names/descriptions.
- Product images, specifications and documents.
- Product type and active/archive status.
- Purchase, cost, retail, wholesale and minimum selling price references.
- Product-supplier relationships.
- Weight and dimensions.
- Warranty duration.
- CSV/XLSX import and export with validation and row-level error reporting.

SKU uniqueness must be enforced within an organization. Barcode uniqueness must follow an explicit organization policy.

## 7.2 Units of measure

Building materials require flexible units. Examples:
- Cement: bag.
- Sand: cubic metre.
- Steel: piece, bundle or ton.
- Tiles: box or square metre.
- Paint: litre or gallon.
- Screws: piece or box.
- Cable: metre or roll.
- Pipes: piece or metre.

Each inventory-managed product must have a defined stock base unit. Conversions must be explicit, versioned or otherwise protected from changing historical quantities. Use decimal quantities, never binary floating point.

A conversion must define its direction and factor unambiguously. For example, if one box contains 1.5 square metres, store the exact conversion rule and use it consistently in purchasing, sales, stock and reporting.

## 7.3 Pricing engine

Centralize price resolution in the backend. Support:
- Retail price lists.
- Wholesale price lists.
- Contractor/customer-group pricing.
- Customer-specific pricing.
- Project quotations.
- Quantity breaks.
- Promotions with start/end dates.
- Branch-specific price lists.
- Authorized manual discounts and minimum-price controls.

Resolve pricing using product, branch, customer, customer group, active price list, quantity, promotion, validity period and authorized override. Store price, discount, tax treatment and currency snapshots on finalized sales lines. Later product price changes must not rewrite historical transactions.

## 7.4 Inventory engine

Inventory is a ledger-backed domain, not merely a quantity field on a product.

Track:
- On-hand.
- Reserved.
- Available.
- Quarantined.
- Damaged.
- Incoming.
- In-transit.

Required records:
- Stock balance by product/variant, warehouse and stock location.
- Immutable stock movement.
- Stock reservation and release.
- Transfer and transfer lines.
- Adjustment.
- Stocktake.
- Goods receipt.
- Batch/lot and serial number where applicable.
- Inventory valuation layers.

Movement types include purchase receipt, sales issue, customer return disposition, supplier return, transfer out/in, adjustment, damage, opening stock and reservation-related events.

Rules:
- All stock-affecting operations run inside database transactions.
- Lock affected balance rows during concurrent operations.
- Prevent negative available stock by default.
- Transfers must have dispatch and receipt stages; support partial receipt.
- Never edit or delete posted movements. Correct them with reversing/compensating movements.
- Maintain a stock ledger and reconcile balances against movements.
- Use weighted average cost initially; keep the design extensible for FIFO.
- Define which statuses contribute to sellable available stock.

## 7.5 Suppliers and procurement

Support supplier profiles, contacts, addresses, supplier product codes, purchase requests, approvals, purchase orders, partial receiving, goods received notes, supplier invoices, invoice matching, supplier returns and payments.

Track ordered, received, rejected and outstanding quantities, unit cost, discounts, freight and landed costs. Configure approval thresholds. Receiving stock must create the corresponding inventory movements.

## 7.6 Customers and CRM

Support retail, wholesale, contractor, construction company and corporate customer records.

Include:
- Contact persons and multiple addresses.
- Customer groups and price lists.
- Credit limit and credit approval.
- Outstanding balance and statement.
- Purchase history.
- Quotations and project orders.
- Communication history.

Credit-limit checks must run on the backend and be concurrency-safe. Any override must require permission and an audit reason.

## 7.7 Sales, quotations and orders

All channels use shared order/sales services:
- POS.
- E-commerce.
- Manual ERP sale.
- Approved quotation conversion.

Support quotations, sales orders, order lines, invoices, payment allocations, partial payments, partial fulfilment, cancellation, returns, refunds and exchanges.

Keep order status, payment status and fulfilment status separate. An order confirmation does not mean payment is captured. Finalized documents must preserve their historical product, unit, price, discount and tax snapshots.

## 7.8 POS

Build a dedicated touchscreen-friendly POS interface.

Features:
- Barcode scan and SKU/product search.
- Cart and quantity editing.
- Customer selection.
- Retail/wholesale pricing.
- Discounts subject to permissions.
- Cash, card-terminal reference, bank transfer and customer-credit payments.
- Split payments.
- Receipt and invoice printing.
- Suspended sales.
- Returns, refunds and exchanges.
- Register opening/closing and cash reconciliation.

Hardware:
- USB HID barcode scanners.
- ESC/POS thermal receipt printers.
- Compatible cash drawers.
- Approved payment terminals.
- Barcode label printers.

Do not assume browser JavaScript can control every USB device. Prefer keyboard-wedge HID scanning where possible. Use browser printing for standard receipts and a tested local print bridge or approved device integration for advanced printer/cash-drawer functions.

Do not build offline-first POS until the online workflow is stable. If offline mode is later approved, require unique transaction IDs, idempotent synchronization, conflict handling, visible sync state and reconciliation tools.

## 7.9 E-commerce

Pages:
- Home.
- Category and product listings.
- Search.
- Product details.
- Cart and checkout.
- Login and registration.
- Customer dashboard.
- Order history and tracking.
- Wishlist.
- Quotation request.
- Return and warranty request.
- Contact, about, terms and privacy pages.

Features:
- Responsive English/Arabic storefront.
- RTL.
- Search and filters.
- Product images and variants.
- Stock availability.
- Public retail prices and approved business pricing.
- Promotions.
- Guest and registered checkout.
- Online payments.
- Store pickup and home delivery.
- Order notifications and downloadable invoices.
- SEO-friendly metadata and URLs.

Never expose private customer prices, credit information or internal stock data through public APIs.

## 7.10 Payments

Use a provider-agnostic payment abstraction. Support cash, card, online gateway, bank transfer, customer credit and split payment.

Implement initiation, authorization, capture, confirmation, failure, refund, allocation, webhook processing and reconciliation.

Requirements:
- Idempotency keys for payment creation and refund requests.
- Webhook signature verification.
- Duplicate event protection.
- Secure provider references.
- Payment audit trail.
- No storage of raw card numbers or CVV.
- Hosted checkout or approved terminal integration wherever possible.

## 7.11 Accounting and finance

Implement double-entry accounting with:
- Chart of accounts.
- Fiscal periods.
- Journal entries and lines.
- General ledger.
- Customer invoices and credit notes.
- Supplier bills and debit notes.
- Customer and supplier payments.
- Expenses.
- Cash and bank accounts.
- Bank reconciliation.
- Cost centres.
- Accounts receivable/payable.

Reports:
- General ledger.
- Trial balance.
- Profit and loss.
- Balance sheet.
- Cash flow.
- AR and AP ageing.
- Customer/supplier statements.
- Inventory valuation.
- Gross profit.

Rules:
1. Every posted journal must balance.
2. Posted journals are immutable.
3. Corrections use reversals.
4. Periods can be locked.
5. Every journal references its source business event.
6. Use decimal amounts and explicit currency.
7. Keep historical account mappings.
8. Post accounting effects transactionally with the source operation or through a reliable outbox pattern.
9. Prevent duplicate journal posting for the same source event.
10. Document the accounting policy for purchase receipt, supplier invoice, sales, COGS, returns, refunds and inventory valuation.

Illustrative sale posting, subject to configured chart of accounts:
- Debit cash/bank/accounts receivable.
- Credit sales revenue.
- Credit tax liability only where applicable and configured.
- Debit cost of goods sold.
- Credit inventory.

Do not present illustrative mappings as a substitute for an approved accounting policy.

## 7.12 Returns, refunds and warranty

Returns:
- Original sale validation.
- Eligibility rules.
- Return reason.
- Inspection and approval.
- Restock/quarantine/damage disposition.
- Supplier return.
- Refund, exchange or credit note.

Warranty:
- Policy and duration.
- Serial number or product linkage.
- Purchase date and warranty start/end.
- Claim intake.
- Inspection.
- Repair, replacement or rejection.
- Reason and service history.

Refunds must never exceed the refundable balance of the original transaction. Returned goods must not become sellable stock until their disposition is approved.

## 7.13 Delivery

Support delivery orders, delivery zones, configurable charges, drivers, vehicles, assignments, scheduling, partial deliveries, tracking, proof of delivery and failed-delivery reasons. Support bulky and truckload orders. Keep delivery charges separately identifiable in accounting.

## 7.14 Employee and operational records

Support employee profiles, employee number, job title, department, branch, attendance, shifts, leave records, payroll records and sales commissions.

Keep calculations configurable. Do not claim statutory payroll or WPS compliance without validated Qatar-specific rules and implementation.

## 7.15 Reporting

Provide filters by date, branch, warehouse, product, category, employee, customer and sales channel.

Reports include sales summary, sales by branch/employee, retail vs wholesale, gross margin, product profitability, inventory valuation, stock movement, low stock, slow-moving stock, purchase analysis, supplier performance, customer balances, cashier performance, refunds, warranty claims and financial statements.

All KPI definitions must be documented. Reports must use backend-calculated values, not browser-side guesses.

---

# 8. Data and database standards

- PostgreSQL is the system of record.
- Use UUID primary keys for most business entities.
- Use Django migrations for schema changes.
- Use `DecimalField` for money and fractional quantities.
- Store explicit currency codes.
- Store timestamps in UTC.
- Add organization ownership to organization-scoped records.
- Use database constraints for critical invariants.
- Index common filters and joins.
- Define deletion and archival rules per entity.
- Preserve historical transaction snapshots.
- Use audit history for sensitive records.
- Avoid cascading deletion of financial, inventory or transactional history.

Important uniqueness/integrity rules include:
- Organization + SKU.
- Organization + barcode according to barcode policy.
- Warehouse + stock location code.
- Branch + register code.
- Organization + document type + document number.
- Unique stock balance for product/variant + warehouse + location + stock status as designed.
- Unique provider + external webhook event ID.
- Unique source event for automated journal posting.
- Refund allocations cannot exceed refundable amount.
- Posted journal totals must balance.

Create:
- `docs/database/ERD.md`
- `docs/database/DATA_DICTIONARY.md`
- `docs/database/DATABASE_CONSTRAINTS.md`

Update these as the real schema evolves. The ERD must describe implemented models, not merely aspirational tables.

---

# 9. API standards

Base path: `/api/v1/`

Use Django REST Framework and publish OpenAPI documentation using drf-spectacular.

API domains:
- Authentication and user profile
- Organizations, branches and warehouses
- Roles and permissions
- Products, categories, brands, units and barcodes
- Price lists and pricing
- Inventory, movements, transfers, stocktakes and reservations
- Suppliers and purchasing
- Customers and CRM
- Quotations, sales, invoices and orders
- POS registers and sessions
- Payments, refunds and webhooks
- E-commerce
- Delivery
- Returns and warranty
- Accounting
- Employees and attendance
- Reports
- Notifications and audit

Standards:
- Consistent JSON response and error formats.
- Pagination, filtering, ordering and search.
- Serializer validation.
- Correct HTTP status codes.
- Permission checks and scoped querysets.
- Idempotency for sensitive create/post operations.
- API versioning.
- Request correlation IDs.
- OpenAPI examples for important endpoints.
- Never expose secrets or internal-only fields.

Do not invent a large API surface before the domain models and workflows are understood. Add endpoints as each phase is implemented.

---

# 10. Frontend and design system

## 10.1 Brand direction

| Token | Value |
|---|---|
| Navy | `#173B57` |
| Blue | `#246BCE` |
| Gold | `#E5A52B` |
| Background | `#F4F6F8` |
| Primary text | `#252D36` |

Typography:
- Inter for English.
- Noto Sans Arabic for Arabic.

Use a consistent spacing scale, accessible contrast, keyboard navigation, responsive layouts and clear form validation.

## 10.2 Three main experiences

1. **ERP administration:** dense but clear data tables, filters, forms, approvals and dashboards.
2. **POS:** large touch targets, minimal navigation, fast barcode/cart/payment workflow.
3. **Storefront:** product discovery, clear prices, cart and simple checkout.

## 10.3 Required design-system documentation

Create:
- `docs/design/DESIGN_SYSTEM.md`
- `docs/design/FIGMA_SCREEN_SPECIFICATION.md`

Document:
- Color and semantic tokens.
- Typography scale.
- Spacing, radii, shadows and breakpoints.
- Buttons, inputs, selects, dialogs, tables, cards, badges, tabs and navigation.
- Form validation and error patterns.
- Loading, empty and error states.
- Responsive behavior.
- English/Arabic typography and RTL rules.
- Screen inventory, screen purpose, layout, components, fields, actions and permissions.

Do not claim that a Figma file exists unless one has actually been created.

---

# 11. Security, privacy and audit

Implement:
- Secure authentication and password hashing.
- RBAC and organization/branch/warehouse isolation.
- Secure session/cookie configuration.
- CSRF protection where applicable.
- Input validation and output encoding.
- ORM-safe database access.
- XSS and injection protections.
- Rate limiting for authentication and sensitive endpoints.
- Secure file upload validation and storage.
- Secret management.
- Audit logs.
- Backup access controls.
- Privacy-aware data retention and deletion policies.

Audit events should include actor, action, entity, entity ID, timestamp, organization, branch where relevant, request/correlation ID and appropriate before/after metadata. Do not log passwords, payment credentials, tokens or unnecessary personal data.

Threat-model payments, refunds, permissions, file uploads, public storefront endpoints and financial posting.

---

# 12. Testing and quality strategy

## 12.1 Test layers

- Backend unit tests: domain services and calculations.
- Backend integration tests: database transactions, permissions and APIs.
- Frontend unit/component tests: forms, tables and critical UI behavior.
- End-to-end tests: complete workflows with Playwright.
- Concurrency tests: stock allocation, checkout, payment and credit limits.
- Security tests: access boundaries, unauthorized actions and webhook validation.
- Operational tests: backup restore, deployment and health checks.

## 12.2 Mandatory critical scenarios

1. User from Branch A cannot access Branch B data without permission.
2. Duplicate SKU/barcode is rejected according to policy.
3. Unit conversion produces correct stock quantities and values.
4. Concurrent checkout cannot oversell the same available stock.
5. POS sale posts the correct stock movement and payment.
6. Online order reserves stock and follows the same inventory rules.
7. Duplicate payment webhook does not create duplicate payment or journal entries.
8. Partial purchase receipt updates received and outstanding quantities correctly.
9. Transfer dispatch and partial receipt update in-transit and destination stock correctly.
10. Refund cannot exceed the original refundable amount.
11. Posted journals balance and cannot be edited.
12. Locked accounting periods reject prohibited postings.
13. Credit sales enforce the approved customer credit limit.
14. Arabic pages render RTL correctly.
15. Receipt printing works on the selected supported hardware.
16. Reports reconcile to underlying ledger records.

Every bug fix should include a regression test where practical.

---

# 13. Development phases and release gates

The project is divided into phases. Each phase contains objectives, implementation sequence, deliverables, tests and exit criteria. A phase is not complete merely because the screens exist.

## Phase 0 — Repository and engineering foundation

**Goal:** Create a reproducible development environment and a safe foundation.

### Tasks
1. Inspect the repository and report its current state.
2. Establish Git conventions, `.gitignore`, `AGENTS.md` and README.
3. Create backend Django project and frontend Next.js project if absent.
4. Configure PostgreSQL and Redis in Docker Compose.
5. Configure Celery worker and health checks.
6. Add environment-based settings and `.env.example`.
7. Add structured logging and request IDs.
8. Add backend and frontend lint/type-check/test commands.
9. Add a basic CI workflow.
10. Add API schema generation.
11. Add a minimal health endpoint and frontend status page.
12. Document local startup, migrations, tests and troubleshooting.

### Deliverables
- Running Docker Compose development environment.
- Django API responds to health checks.
- Next.js application loads.
- PostgreSQL and Redis connectivity verified.
- Celery worker starts and can execute a smoke-test task.
- CI runs lint/type checks and basic tests.
- README and environment documentation.

### Acceptance criteria
- A new developer can start the project using documented commands.
- Services have health checks and restart behavior.
- No secrets are committed.
- Backend and frontend checks pass.
- Database data persists across container restarts.
- CI passes on a clean checkout.

**Gate:** Product owner approves foundation before Phase 1.

## Phase 1 — Identity, organization and access control

**Goal:** Establish secure users and business structure.

### Tasks
1. Implement custom user model before business data migrations.
2. Implement organization.
3. Implement branches.
4. Implement warehouses and stock locations.
5. Implement roles and granular permissions.
6. Implement user-role assignments with scope.
7. Implement branch and warehouse assignments.
8. Implement login, logout, refresh/session strategy and password reset.
9. Implement user administration screens.
10. Implement audit event foundation.
11. Add organization/branch scoping helpers and permission classes.
12. Add seed command for development roles and permissions.

### Deliverables
- Authentication API and UI.
- Organization/branch/warehouse management.
- Role and permission administration.
- Audit log foundation.
- Tests for authentication and access isolation.

### Acceptance criteria
- Users can only access assigned organization/branch/warehouse data.
- Backend denies unauthorized requests even if a user manually changes API IDs.
- Permission checks are tested.
- User and role changes are auditable.
- Super Admin and Business Owner roles can be configured without hard-coded frontend privilege assumptions.

**Gate:** Security and isolation tests pass before product data is introduced.

## Phase 2 — Product catalogue, units and pricing

**Goal:** Build the trusted product and pricing foundation.

### Tasks
1. Implement categories and category hierarchy.
2. Implement brands.
3. Implement products and variants.
4. Implement SKU and barcode records.
5. Implement product images and document metadata.
6. Implement units of measure.
7. Implement controlled unit conversions.
8. Implement supplier-product references.
9. Implement product specifications.
10. Implement price lists and price list lines.
11. Implement quantity breaks and validity periods.
12. Implement customer-group and customer-specific pricing.
13. Implement centralized pricing service.
14. Implement product CRUD, search, filters and import/export.
15. Build ERP catalogue screens.

### Deliverables
- Product catalogue APIs and screens.
- Unit conversion service.
- Pricing engine.
- Import/export with validation report.
- Product and pricing tests.

### Acceptance criteria
- SKU and barcode constraints work.
- Products support required units and fractional quantities.
- Conversion tests cover representative building-material products.
- Backend pricing resolution is deterministic and tested.
- Finalized price snapshots are not affected by later price changes.
- Unauthorized price overrides are rejected and audited.

**Gate:** Product owner validates representative product and pricing scenarios.

## Phase 3 — Inventory, suppliers and procurement

**Goal:** Establish reliable warehouse operations and purchasing.

### Tasks
1. Implement stock locations and stock balance model.
2. Implement immutable stock movement ledger.
3. Implement inventory posting services.
4. Implement reservations and releases.
5. Implement stock transfers with approval, dispatch and receipt stages.
6. Support partial transfer receipts.
7. Implement stock adjustments with reasons and approvals.
8. Implement stocktake sessions and variance posting.
9. Implement batch/serial tracking where required.
10. Implement weighted average costing and valuation records.
11. Implement suppliers and supplier contacts.
12. Implement purchase requests and approvals.
13. Implement purchase orders.
14. Implement goods received notes and partial receipts.
15. Implement supplier invoice matching.
16. Implement supplier returns.
17. Build warehouse and procurement screens.
18. Build low-stock and stock movement reports.

### Deliverables
- Inventory ledger and balance services.
- Warehouse workflows.
- Supplier and procurement workflows.
- Inventory valuation foundation.
- Concurrency and reconciliation tests.

### Acceptance criteria
- Every stock change creates an auditable movement.
- Posted movements cannot be edited or deleted.
- Stock balances reconcile to movements.
- Concurrent operations do not oversell or corrupt balances.
- Negative stock is blocked by default.
- Partial receipts and transfers work correctly.
- Inventory valuation can be reproduced from stored data.

**Gate:** Demonstrate a complete purchase order → goods receipt → stock balance workflow.

## Phase 4 — Sales foundation and physical POS

**Goal:** Enable controlled in-store sales.

### Tasks
1. Implement shared sales order and sales line domain.
2. Implement customer selection and walk-in customer policy.
3. Implement centralized pricing and discount authorization.
4. Implement POS registers and register sessions.
5. Implement cart and barcode lookup.
6. Implement checkout and payment allocation.
7. Implement receipt and invoice numbering.
8. Implement receipt rendering and print workflow.
9. Implement suspended/resumed sales.
10. Implement cash movements and register close/reconciliation.
11. Implement POS returns and refund workflow foundation.
12. Add cashier and manager screens.
13. Test supported barcode scanner and receipt printer hardware.

### Deliverables
- POS interface.
- Register sessions.
- Sales and invoice APIs.
- Payment records for supported in-store methods.
- Printable receipt.
- Cash reconciliation report.

### Acceptance criteria
- Cashier can open a register, scan products, sell, take payment and print a receipt.
- Sale posts stock issue exactly once.
- Split payment allocations sum to the amount due.
- Register close reconciles expected and counted cash.
- Discounts, voids and refunds require appropriate permissions.
- Duplicate checkout requests do not create duplicate sales.

**Gate:** Run a supervised end-to-end test using the selected POS hardware.

## Phase 5 — E-commerce storefront and online checkout

**Goal:** Enable customers to browse and place online orders.

### Tasks
1. Implement public product/category APIs.
2. Build responsive storefront shell and navigation.
3. Build category, search and product detail pages.
4. Implement product filters and sorting.
5. Implement cart persistence and server-side price validation.
6. Implement customer registration/login.
7. Implement guest checkout policy.
8. Implement delivery/pickup selection.
9. Implement online order creation.
10. Implement payment provider abstraction and sandbox adapter.
11. Implement payment webhook verification and idempotency.
12. Implement customer order history and tracking.
13. Add SEO metadata and sitemap/robots handling.
14. Complete Arabic translation and RTL support.

### Deliverables
- Public storefront.
- Cart and checkout.
- Customer account area.
- Online order/payment flow.
- Order notification foundation.

### Acceptance criteria
- Storefront never trusts browser-submitted prices.
- Stock is reserved or allocated using the same inventory services as POS.
- Duplicate payment events do not duplicate orders, payments or journals.
- Customer sees accurate order/payment/fulfilment status.
- English and Arabic checkout workflows are usable.

**Gate:** Complete a sandbox online purchase and refund test.

## Phase 6 — Order fulfilment and delivery

**Goal:** Manage picking, dispatch and delivery across branches.

### Tasks
1. Implement fulfilment orders and picking lists.
2. Implement reservation-to-pick workflow.
3. Implement partial fulfilment.
4. Implement delivery zones and charge rules.
5. Implement driver and vehicle records.
6. Implement delivery assignment and scheduling.
7. Implement dispatch and delivery status transitions.
8. Implement proof of delivery.
9. Implement failed delivery and rescheduling.
10. Implement customer notifications.
11. Implement delivery operations dashboard.

### Deliverables
- Fulfilment and delivery workflows.
- Driver/vehicle management.
- Delivery status and proof records.
- Delivery reporting.

### Acceptance criteria
- Orders can be fulfilled from an authorized warehouse.
- Partial fulfilment does not incorrectly close outstanding lines.
- Delivery status is distinct from payment and order status.
- Proof of delivery is stored and access-controlled.
- Delivery charges are represented correctly in the sale and accounting flow.

**Gate:** Demonstrate an online order through picking, dispatch and delivery confirmation.

## Phase 7 — Accounting and financial control

**Goal:** Implement trustworthy financial records and core financial statements.

### Tasks
1. Define and document accounting policies with the business/accounting owner.
2. Implement chart of accounts.
3. Implement fiscal years and periods.
4. Implement journal entries and journal lines.
5. Implement posting service and balance validation.
6. Implement immutable posted journals and reversal workflow.
7. Implement source-event posting and duplicate prevention.
8. Implement sales, COGS, purchase, inventory and return mappings.
9. Implement customer receivables and supplier payables.
10. Implement payment allocation.
11. Implement expenses and cash/bank accounts.
12. Implement bank reconciliation foundation.
13. Implement period closing and lock controls.
14. Implement general ledger, trial balance, P&L and balance sheet.
15. Implement AR/AP ageing and statements.
16. Reconcile accounting inventory valuation to inventory valuation ledger.

### Deliverables
- Double-entry accounting engine.
- Accounting configuration and mapping.
- Financial reports.
- Reconciliation tools and test evidence.

### Acceptance criteria
- Every posted journal balances.
- Posted journals cannot be edited.
- Reversal entries preserve audit history.
- Duplicate source events cannot create duplicate journals.
- Locked periods reject unauthorized postings.
- Sales, COGS, inventory and payment postings reconcile.
- Reports reconcile to general ledger lines.

**Gate:** Accountant or qualified reviewer validates accounting scenarios before production use.

## Phase 8 — Customer accounts, CRM and credit management

**Goal:** Support ongoing business relationships and wholesale credit.

### Tasks
1. Complete customer profiles and business account records.
2. Implement contact persons and multiple addresses.
3. Implement customer groups and price list assignments.
4. Implement customer statements and purchase history.
5. Implement quotations and approval.
6. Implement quotation conversion to sales order.
7. Implement credit limits and credit approval.
8. Implement credit exposure calculation.
9. Implement payment terms and due dates.
10. Implement reminders and customer communication history.

### Deliverables
- CRM screens and APIs.
- Quotations and project sales workflow.
- Customer statements.
- Credit management controls.

### Acceptance criteria
- Credit exposure includes relevant outstanding balances and commitments according to the approved policy.
- Credit-limit checks are concurrency-safe.
- Overrides require permission, reason and audit record.
- Quotations preserve their terms and price snapshots.
- Accepted quotations convert without duplicating or losing line details.

**Gate:** Validate retail, wholesale and contractor customer scenarios.

## Phase 9 — Returns, warranty, HR and analytics

**Goal:** Complete after-sales operations and management visibility.

### Tasks
1. Complete return authorization and inspection.
2. Implement restock/quarantine/damage dispositions.
3. Implement refunds, exchanges and credit notes.
4. Implement warranty policies and claim intake.
5. Implement repair, replacement and rejection workflows.
6. Implement product serial number linkage where applicable.
7. Complete employee records and branch assignments.
8. Implement shifts, attendance and leave records.
9. Implement configurable payroll records and commissions where approved.
10. Implement sales, stock, purchasing, customer and finance dashboards.
11. Implement CSV/XLSX/PDF report exports where required.
12. Document every KPI and report calculation.

### Deliverables
- Returns and warranty module.
- Employee/attendance records.
- Analytics dashboards and operational reports.

### Acceptance criteria
- Refunds cannot exceed original refundable amounts.
- Returned stock is not sellable until disposition approval.
- Warranty eligibility uses the original sale and policy snapshot.
- Reports reconcile to underlying source records.
- Employee data is restricted by role.
- Payroll is not represented as legally compliant unless separately validated.

**Gate:** Business users validate after-sales and management reporting scenarios.

## Phase 10 — Production readiness and launch

**Goal:** Prepare the platform for controlled real-world operation.

### Tasks
1. Complete security review and threat model.
2. Review all role and data-scope permissions.
3. Run performance tests on key workflows.
4. Test POS devices in the actual operating environment.
5. Test payment provider production configuration.
6. Test database backup and restore.
7. Configure production secrets and storage.
8. Configure HTTPS, domain, reverse proxy and security headers.
9. Configure monitoring, error reporting and alerts.
10. Configure scheduled jobs and task retry policies.
11. Prepare data import and migration plan.
12. Prepare user training and operating procedures.
13. Conduct user acceptance testing.
14. Prepare rollback and incident response plans.
15. Deploy using a documented release checklist.
16. Monitor initial launch and resolve critical issues.

### Deliverables
- Production deployment.
- Backup and recovery runbook.
- Monitoring and incident runbook.
- User training guide.
- UAT sign-off.
- Release notes.

### Acceptance criteria
- Production environment uses managed secrets and secure configuration.
- Backup restore has been demonstrated, not merely configured.
- Critical workflows pass UAT.
- No unresolved critical security or data-integrity defects remain.
- Monitoring and alerting are active.
- Rollback procedure is documented and tested where feasible.

**Gate:** Explicit go-live approval from the business owner.

---

# 14. Cross-phase business acceptance scenario

Use this scenario as an end-to-end regression test as the system matures:

1. A procurement officer creates a purchase order for 100 boxes of tiles from a supplier.
2. The warehouse receives 100 boxes into Warehouse A.
3. The system creates a goods receipt and stock movements, updates stock balances and records valuation.
4. An online customer orders 10 boxes.
5. A POS customer purchases 5 boxes.
6. The system reserves/issues stock without overselling.
7. The online and POS transactions each preserve their own price, payment and customer details.
8. Inventory shows the correct remaining available quantity.
9. Invoices, payment records, accounting entries and audit records are created exactly once.
10. A customer later requests a return for an eligible item.
11. The return is validated against the original sale, inspected and assigned a disposition.
12. The approved refund is limited to the refundable balance.
13. Stock is returned to sellable inventory only if inspection approves it.
14. Reports reconcile with the inventory and accounting ledgers.

This scenario should become an automated end-to-end test, with appropriate test fixtures and isolated test data.

---

# 15. Operational and deployment requirements

## 15.1 Docker services

Development Compose should include:
- Frontend.
- Django API.
- PostgreSQL.
- Redis.
- Celery worker.
- Celery beat only when scheduled tasks require it.

Production may use managed PostgreSQL and managed object storage. Keep the application deployable without Kubernetes.

## 15.2 Configuration

Create `.env.example` with documented variables, for example:
- Django secret key placeholder.
- Debug mode.
- Allowed hosts.
- Database URL/credentials.
- Redis URL.
- CORS and CSRF trusted origins.
- Storage configuration.
- Email provider configuration.
- Payment provider sandbox/production configuration.
- Frontend public API base URL.
- Default timezone and currency.

Never put real values in `.env.example`.

## 15.3 Observability

Implement:
- Structured application logs.
- Request/correlation IDs.
- Error monitoring.
- Health and readiness endpoints.
- Celery task failure visibility.
- Database and queue monitoring.
- Audit logs for business actions.

Do not log secrets or sensitive payment data.

## 15.4 Backups and recovery

Document:
- Database backup frequency and retention.
- Object storage backup/versioning strategy.
- Encryption and access restrictions.
- Restore procedure.
- Recovery point and recovery time objectives approved by the business.
- Periodic restore drills.

A backup is not proven until a restore has been tested.

---

# 16. Definition of done

A feature is complete only when all applicable items are satisfied:

- Requirements and acceptance criteria are clear.
- Data model and migrations are implemented.
- Business logic is in backend services.
- APIs are documented.
- Authorization and data scoping are enforced.
- Frontend workflow is functional and accessible.
- Validation and error handling are implemented.
- Audit behavior is implemented for sensitive actions.
- Automated tests pass.
- Concurrency and idempotency are addressed where needed.
- Documentation is updated.
- No known critical security or data-integrity issue remains.
- The feature integrates with existing modules.

For stock and financial workflows, transaction integrity is mandatory.

---

# 17. Required project documentation

Maintain these files as the implementation evolves:

```text
AGENTS.md
README.md
docs/
├── requirements/
│   ├── SRS.md
│   ├── FUNCTIONAL_REQUIREMENTS.md
│   └── NON_FUNCTIONAL_REQUIREMENTS.md
├── architecture/
│   ├── SYSTEM_ARCHITECTURE.md
│   ├── ARCHITECTURE_DECISIONS.md
│   └── SECURITY_ARCHITECTURE.md
├── database/
│   ├── ERD.md
│   ├── DATA_DICTIONARY.md
│   └── DATABASE_CONSTRAINTS.md
├── api/
│   ├── API_SPECIFICATION.md
│   └── openapi.yaml
├── design/
│   ├── DESIGN_SYSTEM.md
│   └── FIGMA_SCREEN_SPECIFICATION.md
├── development/
│   ├── ROADMAP.md
│   ├── IMPLEMENTATION_STATUS.md
│   ├── DEVELOPMENT_GUIDELINES.md
│   └── TESTING_STRATEGY.md
└── operations/
    ├── DEPLOYMENT.md
    ├── BACKUP_AND_RECOVERY.md
    └── MONITORING.md
```

The agent must create these documents progressively. Do not fill them with fictional implementation details. Clearly label planned, implemented, tested and deferred functionality.

---

# 18. AI coding-agent task protocol

For each task, the agent must return the following summary:

```text
Task:
Phase:
Relevant requirements:
Repository findings:
Implementation plan:
Files to be changed:
Database/migration impact:
Authorization impact:
Business and data-integrity risks:
Tests to add or update:
Acceptance criteria:
```

After implementation, report:

```text
Implemented:
Files changed:
Migrations:
API changes:
UI changes:
Tests executed:
Test results:
Lint/type-check results:
Security considerations:
Documentation updated:
Known limitations:
Recommended next task:
```

If a command cannot be run because a dependency, credential, device or external service is unavailable, state that clearly. Do not fabricate a successful result.

## 18.1 Phase task sizing

Break work into tasks small enough to review independently. A good task usually delivers one cohesive capability, such as:
- Create product category API and tests.
- Add product category management screen.
- Implement unit conversion service and tests.
- Implement stock receipt posting service.
- Add purchase receipt workflow UI.

Avoid a single task such as “build the whole inventory module”.

## 18.2 Human approval checkpoints

The coding agent must stop and request approval:
- After Phase 0.
- Before changing an approved architecture decision.
- Before destructive data migrations.
- Before introducing a new paid external service.
- Before enabling real payment processing.
- Before changing accounting policy.
- Before enabling negative stock or offline POS.
- At each phase gate.

---

# 19. Initial release recommendation

Prioritize the smallest operationally complete release:

1. Phase 0 foundation.
2. Phase 1 identity and organization.
3. Phase 2 catalogue, units and pricing.
4. Phase 3 inventory, suppliers and procurement.
5. Phase 4 POS and sales.
6. Core accounting postings required to keep sales, purchases, cash and inventory auditable.

Then add:
- E-commerce and online payments.
- Fulfilment and delivery.
- Advanced accounting and reconciliation.
- CRM and credit management.
- Returns, warranty, HR and advanced analytics.

Do not defer basic accounting traceability until after the system starts processing real sales. Even if full financial statements arrive later, source transactions must be designed from the beginning to support correct accounting.

---

# 20. First instruction to the coding agent

**Start with Phase 0 only. Do not implement Phase 1 or any business module yet.**

First inspect the repository and produce:
1. Repository assessment.
2. Existing technology and dependency assessment.
3. Proposed folder structure based on the actual repository.
4. Architecture and service diagram.
5. Docker service plan.
6. Environment variable specification.
7. Phase 0 implementation plan.
8. Phase 0 test plan and acceptance checklist.

After the plan is reviewed, implement Phase 0 in small commits or reviewable changes. Run the checks, update the README and implementation status, and report actual results.

Wait for explicit approval before Phase 1.

---

# Appendix A — Important architectural decisions to record

Create architecture decision records (ADRs) for:
- Modular monolith rather than microservices.
- PostgreSQL as the transactional source of truth.
- Organization/branch/warehouse access model.
- Inventory ledger and stock balance strategy.
- Weighted average costing for the initial release.
- Unit conversion representation.
- Centralized pricing service.
- Double-entry accounting and immutable posted journals.
- Payment provider abstraction and webhook idempotency.
- POS hardware integration approach.
- Online-first POS before any offline mode.
- QAR and Asia/Qatar defaults with configurable localization.
- English/Arabic and RTL support.
- Managed production database and object storage.

Each ADR should contain context, decision, alternatives, consequences and date.

# Appendix B — Non-functional requirements baseline

These targets are initial engineering goals and must be validated against hosting and usage assumptions.

- Availability: target 99.5% monthly for the initial production service, excluding agreed maintenance.
- Performance: common ERP read requests should normally complete within 500 ms server-side under expected load; checkout and reports may take longer and must show progress where appropriate.
- Scalability: initial design should support multiple branches, warehouses and at least 25 concurrent staff users without redesign.
- Reliability: business-critical writes must be transactional and idempotent where retried.
- Security: least privilege, secure secrets, protected personal data and audited sensitive actions.
- Maintainability: typed frontend, modular backend, automated tests and current documentation.
- Accessibility: keyboard navigation, visible focus and accessible form labels.
- Localization: English and Arabic, including RTL.
- Recovery: backup and restore objectives must be agreed before production.

# Appendix C — Key terms

| Term | Meaning |
|---|---|
| SKU | Stock Keeping Unit, the business product identifier |
| UOM | Unit of Measure |
| GRN | Goods Received Note |
| POS | Point of Sale |
| RBAC | Role-Based Access Control |
| COGS | Cost of Goods Sold |
| AR | Accounts Receivable |
| AP | Accounts Payable |
| ADR | Architecture Decision Record |
| UAT | User Acceptance Testing |
| Idempotency | Repeating the same request does not create duplicate business effects |
| Stock movement | Immutable record of a quantity change |
| Stock reservation | Quantity committed to an order but not yet issued |
