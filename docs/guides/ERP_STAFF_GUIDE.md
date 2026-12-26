# Jhenaidah ERP: staff guide and playbook

For everyone who works in the ERP and at the till: owners and managers, cashiers and salespeople, storekeepers, buyers, drivers, accountants and HR.

**How to use this guide**
- Read [Part 1](#part-1-getting-started) once.
- Then go to the chapter for your work. Each chapter says who it is for, the steps to follow, and the rules the system enforces.
- The [quick start by role](#quick-start-by-role) tells you which chapters you need.

The ERP and the till are in English. The online shop is in English and Arabic. Money is in Qatari riyals (QAR). Times are shown in Qatar time.

> **Status:** written in December 2026 for the system as built through Phase 9, with later additions such as the shop's search, buy again, quick order and recommendations. Phases 4 to 9 are waiting for owner sign-off. The accounting rules wait for the accountant's validation. Payroll records are **not** statutory payroll and not a WPS salary file. If a screen differs from this guide, the screen is right: tell the system owner so the guide can be fixed.

---

## Contents

- [Part 1: Getting started](#part-1-getting-started)
  - [Signing in and out](#signing-in-and-out)
  - [Finding your way around](#finding-your-way-around)
  - [Why you can or cannot see something](#why-you-can-or-cannot-see-something)
  - [Rules that apply everywhere](#rules-that-apply-everywhere)
  - [Quick start by role](#quick-start-by-role)
- [Part 2: Catalogue and pricing](#part-2-catalogue-and-pricing)
- [Part 3: Selling](#part-3-selling)
  - [The till (point of sale)](#the-till-point-of-sale)
  - [Quotations, sales orders and invoices](#quotations-sales-orders-and-invoices)
  - [Customers, credit and statements](#customers-credit-and-statements)
  - [Customer returns at the counter](#customer-returns-at-the-counter)
  - [Warranty](#warranty)
- [Part 4: Online store operations](#part-4-online-store-operations)
- [Part 5: Fulfilment and delivery](#part-5-fulfilment-and-delivery)
- [Part 6: Stock](#part-6-stock)
- [Part 7: Purchasing](#part-7-purchasing)
- [Part 8: People (HR)](#part-8-people-hr)
- [Part 9: Accounting](#part-9-accounting)
- [Part 10: Reports and dashboards](#part-10-reports-and-dashboards)
- [Part 11: Administration](#part-11-administration)
- [Part 12: Approvals at a glance](#part-12-approvals-at-a-glance)
- [Part 13: Troubleshooting](#part-13-troubleshooting)
- [Part 14: Glossary and document numbers](#part-14-glossary-and-document-numbers)

---

## Part 1: Getting started

### Signing in and out

1. Open the ERP address your manager gave you and go to **/login**.
2. Enter your **username** and password, then sign in. You land on **Overview** (`/erp`).
3. To sign out, use **Sign out** at the top right.

**Rules**
- **Forgotten password:** use the reset link on the sign-in page. A reset link is emailed to the address on your account.
- **Lockout:** too many wrong attempts lock sign-in for a short while (10 a minute by default). Password resets are limited to 5 an hour.
- **Your account:** **My account** (`/erp/account`) shows your username and email and lets you change your password (at least 8 characters, not a common one).
- **Inactivity:** your session ends after a period without use; sign in again.
- **Shared computers:** never share an account. Every action is recorded against the person signed in (see [Audit log](#audit-log)).

### Finding your way around

The sidebar is grouped the way the business works. You only see what your role allows.

| Group | Screens |
|---|---|
| (top) | Overview |
| Catalogue | Products, Catalogue setup, Price lists, Price check |
| Selling | Point of sale, Sales, Quotations, Sales orders, Customers, Customer returns, Registers, Warranty |
| Online store | Online orders, Online returns, Store settings |
| Delivery | Deliveries, My deliveries, Delivery setup |
| Stock | Stock, Transfers, Adjustments, Stocktakes, Warehouses |
| Purchasing | Suppliers, Purchase requests, Purchase orders, Supplier invoices, Supplier returns |
| People | Employees, Attendance, Leave, Payroll records |
| Finance | Accounting, Reports |
| Administration | Branches, Users, Roles, Audit log |
| (bottom) | My account |

**Tips**
- **Go to:** type in the **Go to** box at the top of the sidebar to filter the menu, then press **Enter** to open the first match.
- **On a phone:** the menu folds into one button at the top of the screen.
- **Lists remember their filters:** filters, searches and the page number are kept in the address bar.
  - Reloading, going back from a record, or sending the link to a colleague shows the same list.
  - While the next page or filter loads, the current rows stay on screen, dimmed.
  - An old link to a page that no longer exists opens the last page instead.
- **Reference numbers:** most lists have a search box that takes a document number, for example `INV-DOH-000123` or `WEB-000045`.

### Why you can or cannot see something

Access comes from **roles**, and each role is given to you **for a scope**:
- **Organization:** everything.
- **Branch:** one store or showroom, and what belongs to it.
- **Warehouse:** one stock site.

So a Branch Manager for Doha sees Doha's sales, staff and stock, but not the Industrial Area branch. A storekeeper scoped to the Central Warehouse sees only that warehouse's stock and documents.

**Rules**
- The **server decides** what you may do, not the screen. A button hidden from you would be refused even if you found a way to press it.
- Some areas need an **organization-wide** role: accounting, payroll, users, roles, audit log, store settings, and the organization-wide parts of credit and warranty policies.
- If you need access, ask an administrator to add a role on the [Users](#users) screen. Don't borrow someone else's login.

**Standard roles** (an administrator can change them; see [Roles](#roles)):

| Role | Typical scope | What it is for |
|---|---|---|
| Super Admin | Organization | Unrestricted administration |
| Business Owner | Organization | Overview, approvals, finance and reporting (everything) |
| General Manager | Organization | Cross-branch operations and approvals (everything except changing roles and organization settings) |
| Branch Manager | Branch | Branch sales, POS, online order handling, deliveries, stock moves and approvals, warranty decisions, staff and attendance |
| Inventory Manager | Organization or warehouse | Stock, costs, adjustments, transfers, stocktakes, warehouses, stock reports |
| Warehouse Supervisor | Warehouse | Receiving, picking, dispatch, transfers, adjustments, counts |
| Procurement Officer | Organization | Suppliers, purchase requests and orders, supplier returns |
| Accountant | Organization | Journals, payments, receivables and payables, credit limits, supplier invoices, payroll calculation, reports |
| Cashier | Branch | Till, register sessions, receipts, handing over online pickup orders, warranty intake |
| Salesperson | Branch | Customers, quotations, sales orders, sales, warranty intake |
| HR Manager | Organization | Employee records, attendance, leave |
| Delivery Staff | Branch | Their own assigned deliveries and proof of delivery |

### Rules that apply everywhere

These rules are built into the system. Knowing them saves time.

1. **Nothing posted is ever edited or deleted.** Stock movements, accounting journals, audit entries and payroll approvals are fixed once posted. A mistake is corrected with a **reversal** or a new document that cancels it.
2. **Two people for risky steps (the "four-eyes" rule).** The person who raises one of these cannot approve it: a stock adjustment, a purchase request, a purchase order over the approval limit, a supplier invoice difference, or a month's payroll. See [Approvals at a glance](#part-12-approvals-at-a-glance).
3. **Reasons are required** for corrections, overrides, refunds, voids and rejections. They are kept in the audit log.
4. **Prices come from the system.**
   - The price you see is worked out by the pricing engine (see [Price check](#price-check)).
   - Discounts and manual prices are checked against your permission and the product's minimum price.
   - A sale whose total changed since you priced it is refused, so you can check it again before going ahead.
5. **Quantities are in units.** Each item has a base unit, such as bag, metre or m², and may be sold in other units, such as tonne, roll or box. The system converts. Stock is always shown in the base unit.
6. **Stock can't go negative.** You can't sell, issue or transfer more than is available, where available means on hand minus reserved.
7. **Returned goods go to quarantine.** They are not sellable until someone with stock approval inspects them and puts them back on the shelf or marks them damaged.
8. **Archive, don't delete.** Branches, products, categories, customers and similar records are archived so history stays intact.

### Quick start by role

| You are… | Read these first |
|---|---|
| Cashier | [The till](#the-till-point-of-sale), [Customer returns](#customer-returns-at-the-counter), [Online pickup orders](#handling-pickup-orders), [Warranty intake](#warranty) |
| Salesperson | [Customers](#customers-credit-and-statements), [Quotations to invoices](#quotations-sales-orders-and-invoices), [Price check](#price-check), [The till](#the-till-point-of-sale) |
| Branch Manager | Everything for cashiers and salespeople, plus [Manager approvals at the till](#manager-approvals-at-the-till), [Registers](#registers-and-cash-reconciliation), [Online orders](#part-4-online-store-operations), [Deliveries](#part-5-fulfilment-and-delivery), [Transfers](#transfers-between-warehouses), [Attendance and leave](#attendance-and-shifts) |
| Warehouse Supervisor | [Stock](#part-6-stock), [Receiving goods](#receiving-goods-against-a-purchase-order), [Picking](#pick-lists), [Delivery planning](#planning-and-scheduling-deliveries) |
| Inventory Manager | [Stock](#part-6-stock), [Stocktakes](#stocktakes-counts), [Adjustments](#adjustments), [Valuation](#stock-valuation) |
| Procurement Officer | [Purchasing](#part-7-purchasing), [Suppliers](#suppliers) |
| Driver | [My deliveries](#for-drivers-my-deliveries) |
| Accountant | [Accounting](#part-9-accounting), [Credit limits](#credit-limits-and-holds), [Supplier invoices](#supplier-invoices-three-way-match), [Payroll](#payroll-records) |
| HR Manager | [People](#part-8-people-hr) |
| Owner / General Manager | [Reports](#part-10-reports-and-dashboards), [Approvals](#part-12-approvals-at-a-glance), [Administration](#part-11-administration), [Store settings](#store-settings) |

---

## Part 2: Catalogue and pricing

**Who:** catalogue staff, managers. Everyone can look things up.

### Products

**Products** (`/erp/products`) lists every sellable item. Each item has its own **SKU**: one per variant, such as size or colour. Search by name, Arabic name, SKU, brand or barcode, and filter by category (subcategories included).

**Adding a product** (needs *Create products*):
1. Choose **New product** and fill in:
   - name, plus the Arabic name for the online shop;
   - category, brand and **base unit**;
   - **tracking**: none, batch/lot, or serial number.
2. Add the variants with their SKUs and barcodes.
3. Set the reference prices (retail, wholesale), the **minimum price**, and the cost if you may see costs.
4. On the product page, add:
   - **units of sale** and their conversions, for example 1 tonne = 20 bags or 1 box = 1.44 m²;
   - **specifications**, for example size or grade;
   - **images** (web addresses);
   - **supplier references**.
5. To sell it online, tick **Sell in the online store** and check its web address (slug).

**Rules**
- SKUs are unique in the organization, ignoring upper and lower case. A barcode belongs to one item.
- **Tracking and base unit are fixed once stock has moved.** Choose them carefully.
- **Unit conversions can't be edited:** deactivate a wrong conversion and add the right one. Each unit has its own number of decimal places: you can't sell 1.5 of a whole-number unit.
- Archive products you no longer sell (needs *Archive products*). History stays.
- Costs and purchase prices are only shown to people with *See purchase prices and costs*.

**Bulk import:** **Products → Import** (`/erp/products/import`) takes a CSV or Excel (.xlsx) file.
1. Upload the file.
2. The system checks every row and lists any problems.
3. **Nothing is saved unless every row is valid.** Fix the file and upload again.

You can also export the product list.

### Catalogue setup

**Catalogue setup** (`/erp/catalog`) holds **categories** (a tree), **brands** and **units of measure**. Archive entries instead of deleting them. You need *Manage categories, brands and units of measure*.

### Price lists

**Price lists** (`/erp/price-lists`): a price list sets prices for items, optionally per unit, with quantity breaks and a validity period.

**How the price is chosen**, most specific first:
1. A list for **this customer**.
2. A list for **the customer's group**.
3. The **retail** or **wholesale** list, depending on the customer's price type. Walk-in customers pay retail.

Within the same level, a **branch** list beats an organization-wide list. **Promotions** apply only when they are cheaper. Quantity breaks apply from their minimum quantity.

**To change prices** (needs *Create and change price lists and prices*):
1. Open the list.
2. Add or edit lines: item, unit, price, minimum quantity.
3. Set **valid from** and **valid to** dates for temporary prices.

**Rules**
- Prices already on a quotation, order, sale or invoice **never change** when the list changes. Each document keeps a snapshot of the price.

### Price check

**Price check** (`/erp/price-check`) shows the price the system will charge and **why**: which list and which line. Use it to answer "why is this price different?":
1. Choose the item, unit, quantity, and optionally a customer and branch.
2. To test a manual price, enter it. The screen shows whether **you** may give it.

**Rules**
- Selling below the **minimum price** needs *Sell below a product's minimum price*.
- Any discount needs *Give discounts* in that branch, or a manager's approval at the till.

---

## Part 3: Selling

### The till (point of sale)

**Who:** cashiers, branch managers. Address: **Point of sale** (`/pos`).

#### Before you start: open a register

1. Go to **Point of sale**. If no register is open for you, **Open a register** appears.
2. Choose the **Register**, for example "Doha till 1", and enter the **Opening float**: the cash in the drawer.
3. Confirm. The till is ready: **Scan an item to start a sale**.

A register sells from one warehouse. Only one session can be open on a register at a time.

#### Making a sale

1. **Scan** the barcode, or type a barcode, SKU or name in **Scan or type barcode, SKU or name** and press **Enter**.
   - Scanning the same item again adds to its quantity.
   - The till recognises a scanner by its typing speed. If a scan lands in the quantity, discount or customer field by mistake, it still goes to the cart, and the field is left as it was.
2. **Change quantity or unit** on the cart line, for example from bags to tonnes.
3. **Customer:**
   - Leave it as **walk-in**, optionally with a name and phone. Walk-in customers pay retail prices.
   - Or use **Find customer account** (name, code or phone) to sell at that customer's price type and price lists.
4. **Discount:** enter it on a line if you may give it. If not, the till asks for **Manager approval at payment**: see [Manager approvals at the till](#manager-approvals-at-the-till).
5. Press **Pay**. In the **Payment** window:
   - **Cash:** type the **Cash received**, or tap a quick amount. The till shows the change; **Complete sale** (or Enter) gives change.
   - **Card:** enter the **Card approval code**. **Never type the card number.**
   - **Bank transfer:** enter the **Transfer reference**.
   - **On account:** only with a customer account chosen. Credit is checked; going over the limit needs a reason and *credit override* permission, or a manager's approval. The receipt says the sale is charged to the account and gives the due date.
   - **Split payment:** add several payments. They must add up exactly to the amount due. Card and transfer amounts can't be more than what is still due.
6. **Complete sale.** Then **Print receipt**, which prints an 80 mm receipt from the browser's print window, or **New sale**.

**Rules**
- **Each sale takes its stock out once.** Pressing Complete twice, or a slow network, never makes two sales.
- **Total changed:** if a price changed while you were selling, the till refuses and shows the new total. Check it with the customer.
- **Invoice numbers** look like `INV-DOH-000123`, one series per branch.

#### Suspending and resuming a sale

- **Suspend** parks the current sale, for example while a customer fetches something.
- **Resume sale** lists the branch's suspended sales; pick one to continue.
- A suspended sale you no longer need can be **voided**, with a reason.

#### Cash in and out

**Cash in / out** records cash added to the drawer (**Paid in**) or taken out (**Paid out**), for example change brought in or a petty expense. A reason is required. These amounts count in the drawer's expected cash.

#### Closing the register

1. Press **Close register**.
2. Count the cash and enter **Counted cash**.
3. The session report shows:
   - **opening float**, **cash sales**, **cash refunds**, **paid in** and **paid out**;
   - **expected cash**, **counted cash** and the **difference**;
   - takings by payment method, discounts given, and returns.

**Rules**
- Only the cashier who opened a session, or a manager, can close it.
- A difference is recorded, not hidden. Managers review it under **Registers**.

#### Manager approvals at the till

When a cashier needs something they are not allowed to do, the till shows **Manager approval**. Examples: a discount, a refund, a price below the minimum, going over a customer's credit.

1. The manager enters their **Manager username** and **Manager password** at the till.
2. The approval covers **that one action only**. It can't be reused for another sale.

#### Registers and cash reconciliation

**Registers** (`/erp/registers`) lists the tills, the warehouse each one sells from, and every session with its cash reconciliation. Open a session to see its full report. Managers with *Create and change registers* add and change registers.

### Quotations, sales orders and invoices

**Who:** salespeople and branch managers. This is the trade (business-to-business) flow: **quotation → sales order → invoice(s)**.

#### Quotations

**Quotations** (`/erp/quotations`, numbers `QT-…`):
1. **New quotation:** choose the customer and add lines. Prices are fixed from the price lists **now**. Set the expiry date and payment terms; they default from the customer.
2. **Submit.**
   - If every price and discount is within what you may give, it is **approved** at once.
   - Otherwise it **waits for approval** by someone with *Approve quotations*, usually the branch manager, who approves or rejects it with a reason.
3. **Send the PDF:** the **PDF** link prints exactly what was quoted. A quotation that isn't approved is marked "not a valid offer".
4. When the customer agrees, record **Accept**. An **expired** quotation can't be accepted: **revise** it (a revised draft is repriced) and submit again.
5. **Convert** an accepted quotation to a **sales order**. Every line is copied exactly, with the same quantities, units and prices. A quotation converts only once.

#### Sales orders

**Sales orders** (`/erp/sales-orders`, numbers `SO-…`):
1. **Confirm** the order. Confirming:
   - checks the customer's **credit**. It is refused if the customer is over their limit or on **credit hold**;
   - **reserves the stock** so nobody else can sell it.
2. **Over credit:** someone with *credit override* can confirm with a **reason**. This is recorded and audited. Salespeople don't have this permission; branch managers do.
3. **Invoice** the order in parts or all at once (`CI-…`).
   - Each invoice issues the stock from the reservation and creates a receivable.
   - It is **due** on the invoice date plus the payment terms.
   - The last part takes exactly what remains.
4. **Cancel** a confirmed order to release its reserved stock.

#### Credit notes

On a sales invoice (`/erp/sales-invoices/[id]`), **Credit note** (needs *Refund sales* in the branch) gives money back against the invoice (`CN-…`). A reason is required.
- Tick **goods returned** for lines that come back: they go into **quarantine** at the cost they were issued at.
- Otherwise only the amount is credited.
- The customer's balance and credit exposure drop at once.

### Customers, credit and statements

**Customers** (`/erp/customers`):
- **Customer type and group** decide which price lists apply (retail or wholesale, plus group lists).
- **Opening a customer** shows:
  - profile: commercial registration, tax number, notes;
  - **contacts** (one primary) and **addresses** (billing, delivery or site; one default);
  - **credit**: limit, terms, hold, exposure;
  - **statement**: ledger, open invoices, days overdue, ageing;
  - **purchase history**: till sales, online orders, quotations, orders and invoices in the branches you can see;
  - the **communication log**: calls, emails, visits, meetings and notes. Entries are kept and can't be edited.
- **Customer groups** are managed on the same page.

#### Credit limits and holds

Needs *Set customers' credit limits, payment terms and credit holds*, organization-wide; the Accountant role has it.
1. Open the customer and go to the credit section.
2. Enter the limit, payment terms (days) and hold on or off, with a **reason**. Every change is kept in the credit history.

**Credit exposure** = posted receivables + invoices still posting + confirmed orders not yet invoiced. Receipts reduce it. An advance payment makes room.

**Overdue reminders:** the system checks daily and reminds each customer with overdue invoices **at most once a week**, by email, or as a "call the customer" task if there is no email. You can also send a reminder by hand from the customer.

### Customer returns at the counter

**Till return** (cashier, needs refund permission or a manager's approval):
1. At the till press **Return**.
2. Enter the **Receipt number** (`INV-…`). The sold items appear.
3. Enter the quantities coming back and a **Reason**.
4. Choose **Refund by**: cash or the original method with a reference. For on-account sales, back to the account.
5. Confirm. **Refund recorded** appears; print the refund receipt (`RET-…`).

**Rules**
- **Refund limit:** a refund is proportional to what was paid and never more than the sale. Cash refunds need enough cash in the drawer.
- **Returned goods:** they go to **quarantine**, not back on the shelf.
- **Exchanges:** an exchange is a return plus a new sale.

**Customer returns** (`/erp/sale-returns`) lists till returns and credit notes. Returned goods wait in quarantine until someone with *Approve…* stock permission in that warehouse decides:
- **Back to stock:** sellable again.
- **Damaged:** kept out of sellable stock.

The list has a filter for returns **still waiting** for that decision.

### Warranty

**Who:** cashiers and salespeople take claims in; branch managers decide; owners set policies.

**Policies** (`/erp/warranty/policies`, needs *Create warranty policies*, organization-wide):
- A policy's terms **never change** once created.
- To change cover, give the product or category **another policy from today**. Goods already sold keep the policy they were sold with.

**Taking in a claim** (`/erp/warranty`, needs *Take in warranty claims*):
1. Find the original sale by its **receipt number**, **online order number** or **invoice number**.
2. The system shows whether each item is covered and until when. Cover runs from the sale date, or the hand-over date for online orders.
3. Choose the item, and the **serial number** for serial-tracked goods. Describe the fault and save. The claim number is `WAR-…`.
4. **Inspect:** record what you find, with a note.

**Deciding** (needs *Decide warranty claims*): **repair**, **replace** or **reject** (a reason is required).
- **Replace:** issue stock from a chosen warehouse. The replacement's serial is recorded.

**Completing:** when the work is done. Every step is in the claim's history and the audit log.

**Rules**
- **Limits:** you can't claim more than was sold, or after cover has ended.
- **Serial items:** only one open claim per serial number.

---

## Part 4: Online store operations

**Who:** branch managers and cashiers (orders), managers (returns, refunds), owners (settings).

### Online orders

**Online orders** (`/erp/online-orders`, numbers `WEB-000001`): orders from the online shop. Each order has **three separate statuses**, also shown to the customer:

| Status | Values (examples) |
|---|---|
| Order | Waiting for payment → Confirmed → Completed, or Cancelled / Expired |
| Payment | Not paid → Paid → Refund in progress → Refunded |
| Fulfilment | Not yet prepared → Ready for pickup (pickup) or Partly delivered (delivery) → Handed over |

**Rules**
- **Reserved at checkout:** stock is reserved the moment the order is placed, from the fulfilling warehouse.
- **Unpaid orders expire:** after the store's payment time limit (30 minutes by default) they expire and the stock is released.
- **Late payments:** a payment arriving after cancellation or expiry is refunded automatically.

#### Handling pickup orders

Needs *Prepare online orders and hand them over*, in the pickup branch:
1. Open the paid order and gather the goods.
2. Choose **Mark ready for pickup**. The customer is emailed that the order is ready for collection.
3. When the customer arrives, check their order number and name, then choose **Hand over to customer**. This takes the stock out and completes the order.

#### Delivery orders

Paid delivery orders go to [Fulfilment and delivery](#part-5-fulfilment-and-delivery): pick, plan, schedule, deliver.

#### Cancelling and refunding

- **Cancel** an unpaid or paid order that hasn't been handed over or delivered (needs *Cancel sales* in the order's branch). Reserved stock is released.
- **Refund** a paid order (needs *Refund sales*). The money goes back **through the payment provider**. A refund never exceeds what is left of the payment, and is retried if the provider refuses.
- A refund while a delivery is on the road waits; open deliveries are cancelled.

The customer receives emails, in the order's language, when the order is placed, paid, ready, cancelled and refunded.

### Online returns

**Online returns** (`/erp/returns`, numbers `RMA-…`). Start a return from the online order (**Start a return**).

1. **Ask:** record what the customer wants to return (needs *Create sales*). A return can't ask for more than was handed over, minus returns already open.
2. **Authorise or reject**, with a reason (needs *Refund sales*).
3. **Receive** the goods (needs *Receive transferred stock*). They go to **quarantine**.
4. **Inspect** each line (needs *Approve* stock permission): back to stock, or damaged.
5. **Refund** through the payment provider, for the value received.

### Store settings

**Store settings** (`/erp/store-settings`, needs *Change online store settings*, organization-wide):

| Setting | What it does |
|---|---|
| Store open | Closes or opens the whole online shop |
| Pricing branch | Which branch's price lists the shop uses |
| Delivery warehouse | Where delivery orders are fulfilled from |
| Pickup warehouses | Where customers may collect |
| Delivery fee / free over | Flat-fee fallback; zones (Delivery setup) normally set the charge |
| Allow guest checkout | When off, customers must sign in to order |
| Payment time limit | Minutes before an unpaid order expires |
| Contact phone and email | Shown to customers in the shop |

Choose which products are sold online on each **product's page** (**Sell in the online store**).

---

## Part 5: Fulfilment and delivery

**Who:** warehouse supervisors and branch managers (picking, planning), drivers (delivering), managers (setup).

### Delivery setup

**Delivery setup** (`/erp/delivery-setup`, needs *Manage delivery zones, drivers and vehicles*):

| Item | Details |
|---|---|
| **Zones** (whole store) | Name in both languages, the areas covered, the **base fee**, **free over** (an order subtotal above which delivery is free), and a **heavy-load fee** above a weight in kg |
| **Drivers** (per branch) | Name, phone, licence; optionally linked to a staff login so they see **My deliveries** |
| **Vehicles** (per branch) | Plate, type, capacity in kg |

### The deliveries dashboard

**Deliveries** (`/erp/deliveries`) shows the day's work:
- orders **to pick**;
- orders **to plan**;
- the day's deliveries by status and driver;
- **failed deliveries** to reschedule.

You can also search and filter all deliveries.

### Pick lists

**Pick lists** (`/erp/pick-lists`): what to take off the shelves for paid delivery orders, **by location**.
1. Start a pick list from the deliveries day plan. It lists the reserved stock, by location and lot, for what isn't picked yet.
2. Pick the goods and **confirm** the quantities actually picked. **Short picks** are allowed; the rest stays open for a later pick list.

### Planning and scheduling deliveries

1. **Plan** a delivery for the picked goods.
2. **Schedule** it: choose the **date**, **time slot**, **driver** and **vehicle**. The screen shows each vehicle's booked load. A vehicle can't be booked over its capacity for that date and slot.
3. The customer is emailed when it is scheduled.

**Status path:** planned → scheduled → out for delivery → delivered, or failed.

**Rules**
- **Cancelling:** a delivery can be cancelled before dispatch.
- **History:** every step is in the delivery's history and the audit log.
- **Separate statuses:** delivery status is separate from the order's payment and order status.

### For drivers: My deliveries

**My deliveries** (`/erp/my-deliveries`) shows only the deliveries assigned to you. It works on a phone.

1. Open the delivery and **dispatch** it when you leave. The customer is emailed that it is on its way, with your name.
2. At the customer, **confirm delivery**:
   - enter the **recipient's name**;
   - capture a **signature** (drawn on screen) **or** a **photo**. PNG or JPEG only, up to 5 MB;
   - if the customer accepts fewer goods than sent, enter the **accepted quantities**. The rest stays open.
   - GPS location is added if your phone allows it.
3. **Could not deliver:** choose **failed** and pick a **reason**. The goods stay picked and reserved, and the office reschedules.

**Rules**
- **Proof is required:** a delivery can't be confirmed without proof. A blank name or an invalid image is refused.
- **Proof files are private:** they are only visible to staff in scope and to the assigned driver.
- **Stock leaves when delivered:** stock is issued when the customer receives the goods, not when the van leaves.

### Delivery report

**Delivery report** (`/erp/delivery-report`) shows deliveries scheduled in a period by **driver** and by **zone**, with first-attempt success. Cancelled deliveries are left out.

---

## Part 6: Stock

**Who:** inventory managers, warehouse supervisors, branch managers.

### Reading stock levels

**Stock** (`/erp/stock`) shows, per item and warehouse, in the **base unit**:

| Column | Meaning |
|---|---|
| On hand | Physically present and sellable |
| Reserved | Promised to orders (online orders, confirmed sales orders) |
| **Available** | On hand − reserved: what can be sold |
| Damaged | Kept apart, not sellable |
| Incoming | On open purchase orders |
| In transit | On transfers dispatched but not yet received |
| Minimum | The reorder level |

Use **low stock** to see items at or below their minimum. **Reorder rules**, a minimum and a reorder quantity per item and warehouse, are set on the same screen.

### Stock movements

**Stock movements** (`/erp/stock/movements`) is the full history of every change, newest first. Filter by warehouse, movement type (receipt, sale issue, transfer in or out, adjustment, stocktake gain or loss, damage, write-off, reservation, reversal and others), text, and dates. **Download CSV** needs *Export reports*.

**Rules**
- **Movements never change:** a wrong movement is undone with **Reverse…**, which needs *Approve…* stock permission. That posts an equal and opposite movement.

### Transfers between warehouses

**Transfers** (`/erp/transfers`):
1. **Create** a transfer: the from and to warehouses, items and quantities (needs *Create, dispatch and cancel stock transfers*).
2. **Approve** (needs *Approve…* stock permission).
3. **Dispatch** at the sending warehouse. The stock is now **in transit**.
4. **Receive** at the other end, all at once or **in parts** (needs *Receive transferred stock*).

A transfer can be cancelled before it is dispatched.

### Adjustments

**Adjustments** (`/erp/adjustments`) are corrections with a reason, for example breakage or a found item.
1. **Raise** an adjustment: items, quantity up or down, reason (needs *Raise stock adjustments*).
2. **Submit.**
3. **Someone else approves or rejects** it (needs *Approve…*). Stock changes only on approval. **The person who raised it can't approve it.**

### Stocktakes (counts)

**Stocktakes** (`/erp/stocktakes`):
1. **Start** a count for a whole warehouse or one location. The system records what it **expects** at that moment.
2. **Count** and enter the quantities found (needs *Start and count stocktakes*).
3. **Post** (needs *Approve…*). Only the **differences** are applied, as stocktake gains or losses.

### Warehouses and locations

**Warehouses** (`/erp/warehouses`) lists the stock-holding sites and their **locations**: racks, bins, yards. They need *Create and change warehouses* to change.

### Batches and serial numbers

Items tracked by **batch/lot** or **serial number** ask for the lot or serial when they are received, sold, transferred or claimed under warranty. A serial can be sold once, and can have only one open warranty claim.

### Stock valuation

**Stock valuation** (`/erp/stock/valuation`) values stock at **weighted average cost** across all warehouses.
- Every figure is the sum of posted movements, so it can always be rebuilt.
- Stock in transit isn't included.
- Costs need *See purchase prices and costs*.

---

## Part 7: Purchasing

**Who:** procurement officers, warehouse staff (receiving), accountants (supplier invoices).

### Suppliers

**Suppliers** (`/erp/suppliers`) holds suppliers with their contacts and terms. Link suppliers to items, with the supplier's own product code and price, on each product page.

### Purchase requests

**Purchase requests** (`/erp/purchase-requests`) are requests for stock to be bought.
1. **Create** and **submit** (needs *Create purchase requests and orders*).
2. **Someone else approves** or rejects it.
3. **Convert** an approved request to a **draft purchase order** for a chosen supplier.

### Purchase orders

**Purchase orders** (`/erp/purchase-orders`):
1. Create or convert a draft, then **submit**.
   - **Within the approval limit:** approved on submission.
   - **Above the limit:** waits for a **second person** with *Approve purchase requests, orders and invoice differences*.
2. Send the order to the supplier.
3. **Receive** deliveries against it. A purchase order can be received in parts.
4. **Close short** when the rest won't come, or **cancel** an order before anything is received.

### Receiving goods against a purchase order

Needs *Receive goods against purchase orders*:
1. Open the purchase order and choose **Receive**.
2. For each line enter:
   - the quantity **received**;
   - any **rejected** quantity, which doesn't enter stock;
   - **lots or serials** for tracked items.
3. Add **freight** if there is any. It is spread into the cost.
4. Post. The goods enter stock in the receiving warehouse and the average cost updates.

### Supplier invoices (three-way match)

**Supplier invoices** (`/erp/supplier-invoices`, needs *Record supplier invoices*):
1. **Record** the supplier's bill from its purchase order.
2. The system **matches** the bill to the purchase order and the goods received (a **three-way match**), within a price tolerance.
   - A **duplicate** bill number for the same supplier is refused.
3. **Differences** outside tolerance need **acceptance by another person** with approval permission.
4. Accepted bills post a payable in accounting. Payment is made under [Payments](#payments-and-allocation).

### Supplier returns

**Supplier returns** (`/erp/supplier-returns`, needs *Return goods to suppliers*): goods sent back to a supplier leave stock **at their average cost** as soon as the return is saved.

---

## Part 8: People (HR)

**Who:** HR managers (everything), branch managers (their branch's staff and attendance), accountants and owners (payroll).

**Who sees what**

| Role | Employee records | Personal details | Pay |
|---|---|---|---|
| Branch Manager | Their branch's staff | No | No |
| Cashier | None | No | No |
| HR Manager | Everyone | Yes | No |
| Accountant | Everyone | No | Yes (and calculates payroll) |
| Owner / General Manager | Everyone | Yes | Yes (and approves payroll) |

Moving an employee to another branch moves who can see them. Audit records name the fields that changed, but not their values.

### Employees

**Employees** (`/erp/employees`, numbers `EMP-0001`):
- **Add an employee:** full name and Arabic name, job title, **works at** (branch), hire date, phone and email.
  - The ID number and IBAN are visible **only to HR**.
  - An employee can optionally be linked to their staff login.
- **Departments** and **dated branch assignments**: one current main branch at a time.

### Attendance and shifts

**Attendance** (`/erp/attendance`, needs *Plan shifts, record attendance and ask for leave* for the branch):
- **Plan shifts.** Shifts for the same person can't overlap.
- **Record attendance**: one record per person per day, with in and out times.
- **Correcting** a day needs a **reason**. The before and after are kept in the audit log.

### Leave

**Leave** (`/erp/leave`):
1. **The branch asks** for leave for a staff member: type, dates, note.
2. **HR approves or refuses** it.

Leave types (annual, sick, unpaid, …) are configurable as paid or unpaid. **Approved unpaid leave** reduces that month's payroll record.

### Payroll records

**Payroll records** (`/erp/payroll`, organization-wide only).

> Payroll here is a **record**, **not statutory payroll** and **not a WPS salary file**. It is not posted to the accounting ledger. Every payroll screen repeats this notice.

1. Set each employee's **pay terms** (needs *Set pay terms…*). Terms are dated and include allowances, deductions and a **commission rate**.
2. **Calculate** the month. The calculation:
   - pro-rates joiners and leavers;
   - deducts approved unpaid leave;
   - adds commission on net sales.
3. **Someone other than the person who calculated it approves** it (needs *Approve a month's payroll record*, held by the owner and general manager).

Definitions of every figure are in `docs/development/KPI_DEFINITIONS.md`.

---

## Part 9: Accounting

**Who:** accountants, owners. Everything here needs **organization-wide** access.

> The starting chart and the posting rules are a **draft for the business's accountant to validate** (`docs/accounting/ACCOUNTING_POLICY.md`, section 8). Don't rely on the books for statutory reporting until that sign-off is recorded.

### How the books are filled

**Accounting** (`/erp/accounting`): double-entry books posted **automatically** from operations. Each event becomes **one journal**:
- sales, returns and cash in or out at the till;
- online payments and refunds;
- stock movements;
- deliveries and delivery charges;
- supplier bills and payments.

**Posting events** (`/erp/accounting/events`) shows events that **could not post**, with the reason, for example a closed period or a missing mapping. Fix the cause, then **retry** (needs *Post and reverse manual journals; retry automatic postings*). A source can never post twice.

### Chart of accounts

**Chart** (`/erp/accounting/chart`, needs *Manage the chart of accounts…*) shows the accounts with their type, category and Arabic name, plus dated **mappings**: which account each kind of event posts to.

**Control accounts** (receivables, payables, inventory) are posted **only from their documents**, never by a manual journal.

### Journals

**Journals** (`/erp/accounting/journals`):
1. **New journal** (`/erp/accounting/journals/new`) is saved as a **draft**. The screen shows any difference until debits equal credits.
2. **Post** (needs *Post and reverse manual journals*). Nothing reaches the ledger until it is posted.

**Rules**
- **Posted journals never change.** Correct a manual journal with **Reverse**. Both journals stay posted and linked.
- **One reversal only:** a journal can be reversed once.

### Payments and allocation

**Payments** (`/erp/accounting/payments`, needs *Record supplier payments, customer receipts and expenses…*):
1. **Pay a supplier** or **receive from a customer**, choosing the cash or bank account.
2. **Allocate** the amount to their open documents (bills or invoices).

**Rules**
- **Unallocated money stays on the account as a credit.**
- **Mistakes:** a wrong payment is **voided**, which posts a reversing journal.

### Expenses

**Expenses** (`/erp/accounting/expenses`): paid from a cash or bank account and **posted at once**. A mistake is **voided** with a reversing journal.

### Bank reconciliation

**Bank** (`/erp/accounting/bank`):
1. Enter the bank statement lines.
2. **Match** each statement line to a ledger line of the same amount. Matching links them and never changes a posted journal.
3. The screen compares the ledger balance with the statement balance and lists the open items that explain the difference.

### Periods and closing

**Periods** (`/erp/accounting/periods`): each fiscal year has 12 monthly periods.

| State | Postings allowed |
|---|---|
| **Open** | Normal postings |
| **Closed** | Only by people with *Close, reopen and lock accounting periods* |
| **Locked** | None. Final; can't be reopened |

**Rules**
- **Closing waits for open work:** a period can't be closed while postings or drafts are waiting.
- **Locking goes in order:** periods are locked in date order.

### Accounting reports

**Accounting reports** (`/erp/accounting/reports`) are all read from posted journal lines, so they reconcile to the general ledger:
- general ledger and **trial balance**;
- **profit and loss**, by branch as the cost centre, and **balance sheet**;
- **receivables and payables ageing** by due date: not due, 1–30, 31–60, 61–90 and over 90 days;
- party **statements** with opening and closing balances;
- **inventory reconciliation**: the accounting inventory against the stock valuation, per branch, plus goods in transit;
- **source reconciliation**: eight operational totals against the ledger. Each should be zero.

---

## Part 10: Reports and dashboards

**Reports** (`/erp/reports`, needs *View reports*).

**Dashboards:** sales, stock, purchasing, customers and finance. Each has headline figures, a daily series and breakdowns, built from the same queries as the reports.

**Reports** (open one, then filter by date, branch, warehouse, category and channel):

| Report | Shows |
|---|---|
| Sales summary | Sales by day, branch and channel |
| Sales by employee | Who sold what |
| Refunds | Refunds and returns |
| Product profitability | Margin per product (needs cost permission) |
| Stock valuation | Value at average cost |
| Low stock | Items at or below minimum |
| Slow-moving stock | Items not selling |
| Purchase analysis | Purchasing by supplier and item |
| Customer balances | What customers owe |
| Warranty claims | Claims and outcomes |

**Rules**
- **Scope:** you see only your branches, or your warehouses for stock.
- **Cost and margin** need *See purchase prices and costs*.
- **Exports** (CSV, Excel, PDF) need *Export reports* and are recorded in the audit log.
- **Definitions:** every figure is defined in `docs/development/KPI_DEFINITIONS.md`.

---

## Part 11: Administration

**Who:** administrators, owners.

### Branches

**Branches** (`/erp/branches`) lists stores and showrooms, with the **receipt details** printed on till receipts: Arabic name, address, email. Branches are archived, never deleted.

### Users

**Users** (`/erp/users`, needs *Create, change and deactivate staff users…*):
1. **Add a user:** username, name, email, phone, language.
2. Open the user and **add role assignments**: a role plus a scope (organization, a branch, or a warehouse). One user can hold several.
3. **Deactivate** users who leave, rather than deleting them.

### Roles

**Roles** (`/erp/roles`): a role is a set of permissions.
- Create and edit roles (needs *Create and change roles*).
- **You can only grant permissions you hold yourself across the whole organization.**
- New permission keys added in later phases aren't added to roles automatically once a role has been edited. Add them here when needed.

### Audit log

**Audit log** (`/erp/audit`, organization-wide) records who did what and when: sign-ins, user and role changes, document actions, approvals, overrides, exports, corrections. Entries can't be edited or deleted. Each entry carries a request ID that links it to the system logs.

---

## Part 12: Approvals at a glance

| Action | Raised by | Approved by | Same person allowed? |
|---|---|---|---|
| Stock adjustment | *Raise stock adjustments* | *Approve…* (stock) | **No** |
| Stocktake posting | Counter | *Approve…* (stock) | Yes, but posting is a separate step |
| Transfer | *Create… transfers* | *Approve…* (stock) | Yes |
| Purchase request | *Create purchase requests* | *Approve purchase…* | **No** |
| Purchase order over the limit | *Create… orders* | *Approve purchase…* | **No** |
| Supplier invoice difference | *Record supplier invoices* | *Approve purchase…* | **No** |
| Quotation with discount beyond your limit | Salesperson | *Approve quotations* | **No** |
| Sales order over credit | Salesperson | *Credit override* + reason | n/a |
| Till discount, refund, below-minimum price, credit override | Cashier | Manager at the till (one action only) | n/a |
| Online return | *Create sales* | *Refund sales* (authorise), *Approve…* (inspect) | Separate steps |
| Warranty decision | *Take in claims* | *Decide warranty claims* | Separate step |
| Leave | Branch (*attendance manage*) | HR (*employees manage*) | Separate step |
| Payroll month | *Calculate payroll* | *Approve payroll* | **No** |
| Manual journal | Accountant (draft) | *Post…* | Yes |

---

## Part 13: Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| A menu item is missing | Your roles don't include it, or it needs organization-wide scope | Ask an administrator ([Users](#users)) |
| "Not found" for a record a colleague can open | It belongs to a branch or warehouse outside your scope | Ask someone in scope, or for access |
| The till says the price or total changed | A price list changed, or a promotion started or ended | Check the new total with the customer and continue |
| "Insufficient stock" / can't sell | Available = on hand − reserved; reserved stock belongs to orders | Check **Stock** for reservations; transfer stock in |
| Discount refused | No *Give discounts* in this branch, or below the minimum price | Use **Manager approval** |
| Sales order won't confirm | Customer over the credit limit or on hold | Take a payment, ask the accountant to review credit, or a manager overrides with a reason |
| Quotation can't be accepted | It has expired | Revise it (it is repriced) and submit again |
| Returned goods not sellable | They are in quarantine | Someone with stock approval puts them back to stock or marks them damaged |
| Adjustment "can't approve your own" | Four-eyes rule | Ask another approver |
| Register difference at close | Counted cash ≠ expected | Recount; check paid-in and paid-out entries; a manager reviews under **Registers** |
| Online order shows "expired" | Not paid within the time limit | The customer orders again; the stock was released |
| A posting is stuck in **Posting events** | Closed period, missing mapping, or similar | Fix the cause, then **Retry** (accountant) |
| Period won't close | Postings or drafts still waiting | Post or clear them, then close |
| A list shows "Invalid page" | Old link | Reload: lists move to the last page that exists |
| Delivery won't confirm | Missing recipient name or proof, or a wrong file type | Add the name and a signature or a JPEG or PNG photo up to 5 MB |
| Payroll can't be approved | You calculated it | Another approver must approve |

If something looks wrong and isn't covered here, note:
- the screen address;
- the document number;
- the time;
- what you expected.

Then tell the system owner. The audit log and request ID let them trace it.

---

## Part 14: Glossary and document numbers

| Term | Meaning |
|---|---|
| Base unit | The unit stock is kept in (bag, metre, m², piece…) |
| Available | On hand − reserved |
| Quarantine | Returned stock waiting for inspection; not sellable |
| Reservation | Stock promised to an order; others can't sell it |
| Weighted average cost | Stock cost recalculated on each receipt |
| Scope | Where a role applies: organization, branch or warehouse |
| Four-eyes | A second person must approve |
| Reversal | A new posting that cancels an earlier one; both stay on record |
| Exposure | What a customer owes plus what they have committed to |
| Snapshot | A copy of the price taken when a document was made; later list changes don't affect it |
| Posting event | A business event waiting to become a journal |

| Prefix | Document |
|---|---|
| `INV-<branch>-` | Till sale / receipt |
| `RET-<branch>-` | Till return / refund receipt |
| `SES-` | Register session |
| `WEB-` | Online order |
| `RMA-` | Online return |
| `QT-` | Quotation |
| `SO-` | Sales order |
| `CI-` | Sales invoice (trade) |
| `CN-` | Credit note |
| `WAR-` | Warranty claim |
| `EMP-` | Employee |

---

*Maintained alongside the code. When a screen or rule changes, update this guide in the same change. Spec: `Jhenaidah_Building_Materials_Product_Development_Document.md`. Rules in detail: `docs/development/IMPLEMENTATION_STATUS.md`.*
