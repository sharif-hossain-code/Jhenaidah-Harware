# Product

<!-- impeccable:product-schema 1 -->

Durable product context for design work. The full specification is
`Jhenaidah_Building_Materials_Product_Development_Document.md`; it wins where the two disagree.

## Platform

web

## Users

Customers are evenly mixed between trade and retail; neither group is secondary:

- **Trade:** contractors, fit-out firms and tradesmen buying in volume, on account, at wholesale,
  contractor or customer-specific prices, often through quotations.
- **Retail:** homeowners, handymen and small shops buying over the counter or online at public
  retail prices.

Staff run the business on the same system, each with a different job (spec section 4.1): cashiers
at the till, salespeople on quotations and accounts, warehouse and inventory staff on receiving,
picking, transfers and stocktakes, procurement on suppliers and purchase orders, accountants on
journals and payments, HR on employee records, delivery staff on assigned drops, and managers and
the owner on approvals, reports and dashboards. Users can hold different roles in different
branches.

## Product Purpose

One integrated platform for a multi-branch, multi-warehouse hardware and building-materials
business in Qatar, replacing spreadsheets and standalone tools. The POS, the online store and the
ERP share one backend and one set of records: catalogue, pricing, inventory, purchasing, sales,
payments, double-entry accounting, delivery, returns, warranty, HR records and reporting.

Success means stock, money and orders always agree: accurate on-hand, reserved and available stock
per warehouse; a sale that updates stock, payment, invoice, customer history and the ledger at once;
online and in-store sales that never oversell the same stock; reliable register opening and
closing; and financial reports derived from posted entries.

## Positioning

Customers choose the business for four things together, and the product must stay true to all of
them:

1. **Range in stock:** a wide range across branches, so a customer finds everything for a job in
   one place.
2. **Trade pricing:** competitive wholesale, contractor and customer-specific prices alongside
   public retail prices.
3. **Fast delivery:** dependable delivery to sites and homes.
4. **Personal service:** staff who know the trade, advise on materials and remember regulars.

## Operating Context

Three experiences, one backend (spec section 10.2):

- **ERP** (`/erp`): dense but clear tables, filters, forms, approvals and dashboards for back-office
  staff, scoped by branch and warehouse permissions.
- **POS** (`/pos`): a touchscreen till with large targets and minimal navigation, built around
  keyboard-wedge USB barcode scanners, browser-printed ESC/POS thermal receipts, cash drawers and
  payment terminals; register sessions are opened, reconciled and closed each shift.
- **Storefront** (`/[lang]`): product discovery, stock availability, clear prices, cart, guest and
  registered checkout, store pickup or home delivery, order tracking and customer accounts.

Documents the business issues and relies on: till receipts in the owner's chosen bilingual layout,
quotations, sales orders, invoices, credit notes, purchase orders, pick lists, delivery notes and
proof of delivery, return authorisations (`RMA-`) and warranty claims (`WAR-`).

## Capabilities and Constraints

- Phases 0 to 9 are implemented and awaiting owner approval; Phase 10 (production readiness) is
  planned. See `docs/development/IMPLEMENTATION_STATUS.md`.
- Stack: Next.js 16 (Cache Components), React 19, Tailwind CSS 4, React Hook Form with Zod,
  TanStack Query; Django REST backend. Business rules, prices, stock and permissions are decided
  by the backend; the frontend only decides what to show.
- Qatar defaults: QAR, `Asia/Qatar`, dates as `DD/MM/YYYY`, phones with `+974`. English is the
  default language; Arabic is required, with full RTL layouts.
- Money and quantities are exact decimals. Order, payment and fulfilment statuses are separate:
  an order confirmation does not mean payment was captured.
- Public pages must never show private customer prices, credit information or internal stock data.
- Payments are sandbox only; no real gateway has been chosen.
- Payroll records are not statutory payroll and not a WPS file. Do not claim Qatar tax, consumer
  protection, payroll or WPS compliance.
- Out of scope for the first release: native mobile apps, offline-first POS, live GPS fleet
  tracking, advanced route optimisation, loyalty programmes and marketplace sellers.
- Spec section 10.3 requires `docs/design/DESIGN_SYSTEM.md` and
  `docs/design/FIGMA_SCREEN_SPECIFICATION.md`; neither exists yet. No Figma file exists.

## Brand Commitments

- Name: **Jhenaidah Building Materials & Hardware** (Arabic: جهينيداه لمواد البناء والأدوات).
- A finished logo exists but is not yet in the repository; use it once supplied and do not invent
  a replacement mark.
- Spec section 10.1 brand tokens: navy `#173B57`, blue `#246BCE`, gold `#E5A52B`, background
  `#F4F6F8`, primary text `#252D36`; Inter for English and Noto Sans Arabic for Arabic. They are
  implemented in `frontend/src/app/globals.css`.
- The till receipt layout is the owner's confirmed choice (December 2026) and is not to be
  restyled without the owner.

## Evidence on Hand

- **Exists, not yet in the repository:** the logo and photographs of the stores. Ask for the files
  before designing surfaces that need them.
- **Does not exist:** product photography. Do not fabricate product images, and do not present
  stock or illustrative images as the company's own products.
- **Placeholders only:** seeded branch details, contact details (`info@example.com`,
  `+974 4400 0000`) and sample data are development data, not real facts.
- **None supplied:** testimonials, customer names, delivery-time promises, price guarantees,
  awards or statistics. Do not invent them; delivery speed is a positioning fact, not a quotable
  promise, until the owner states one.

## Product Principles

1. **Speed at the counter and on the floor.** Cashiers, warehouse staff and managers work under
   time pressure; the fastest correct path wins over any decoration.
2. **Trade and retail are equals.** Every buying flow serves a contractor on account and a walk-in
   customer without making either feel secondary.
3. **The numbers are always true.** Stock, prices, payment status and totals shown anywhere come
   from the backend's single record and are never approximated or implied.
4. **Bilingual by default.** Arabic and RTL are first-class, never a translated afterthought.
5. **Traceable, not editable history.** Posted documents, movements and journals are corrected with
   new records, and the interface makes that history visible rather than hiding it.

## Accessibility & Inclusion

Accessible contrast, full keyboard navigation and clear form validation (spec section 10.1);
large touch targets on the POS (section 10.2); correct Arabic typography and mirrored RTL layouts.
