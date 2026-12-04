# User training guide

A short guide for each role, for the training sessions before go-live. Run each session
on the **staging** copy (never on the live system) with the sample data, then hand the
user their own login. Allow 1 hour for cashiers and 2 hours for managers. Each person
signs the attendance sheet at the end of the UAT plan.

Everyone:

- Sign in at the ERP address with your own username. Never share a login: every sale, refund and change is recorded against it.
- Use **Sign out** when you leave a shared computer. The system also signs you out after 12 hours without activity.
- If you see an error, note the reference shown with it (the request id) and tell your manager. It lets support find exactly what happened.
- You only see what your role allows. If you need more, ask the owner; do not borrow a login.

## Cashier

**Your day:**

1. **Open the register:** go to **Till**, choose your register, and count the opening float into the box.
2. **Sell:** scan or type the barcode, SKU or name. Change the quantity or unit (for example a box instead of m²). For a trade customer, use **Find customer account** first so that their prices apply.
3. **Take payment:** cash (type what was handed over; the change is shown), card or a split. Check the total before you press **Pay**. A sale cannot be paid twice, even if you press twice.
4. **Discounts beyond your limit and refunds** need a manager: they type their own username and password at your till. This is recorded.
5. **Returns:** find the sale by its number, choose the lines and quantities, and give the reason. Returned goods go to quarantine until the stock team inspects them.
6. **Warranty claims:** search the sale, check that the item is covered, and take the claim.
7. **Close the register:** count the cash and enter it. The system shows any difference against what it expected; the manager reviews it.

**Practise:** sell 3 bags of cement and 2 boxes of tiles for cash; sell to a trade customer on account; ask for a manager discount; refund one item.

## Salesperson

- **Customers:** create or update customer accounts, contacts and addresses. Credit limits are set by the accountant, not by you.
- **Quotations:** create one, add lines, and send it as a PDF. A discount beyond what you may give waits for a manager's approval. When the customer accepts, convert it to a sales order.
- **Sales orders:** confirm the order. If the customer is over their credit limit, the system refuses with the figures. Only a manager can override it, with a reason.

**Practise:** quote a contractor 200 bags with a discount, get it approved, convert it and confirm the order.

## Branch manager

Everything a cashier and salesperson does, for your branch, plus:

- **Approvals at the till:** discounts, refunds, opening a cash drawer without a sale.
- **Register closing:** review each till's count and difference.
- **Online orders** for pickup at your branch: prepare, mark ready, hand over.
- **Returns and warranty:** authorise returns; decide repair, replace or reject on claims.
- **Staff:** record attendance (corrections need a reason), plan shifts, ask for leave. HR approves leave.
- **Reports:** your branch's sales, refunds and stock, with dashboards. Downloading reports needs the export permission.

**Practise:** approve a refund at a till; close a register with a difference; authorise and inspect an online return.

## Inventory manager and warehouse supervisor

- **Receiving:** open the purchase order and receive what arrived. Record rejected quantities with a reason, and the lot or serial numbers where the product needs them.
- **Transfers** between warehouses: send, then receive at the other end. Stock is "in transit" in between.
- **Adjustments and stocktakes:** count, enter and submit. A second person approves. Stock records are never edited, only corrected with a new movement.
- **Inspections:** returned goods wait in quarantine until you inspect them: back to stock or damaged.
- **Low stock:** **Reports → Low stock** lists items below their reorder level.

**Practise:** receive a delivery with one damaged box; transfer 20 bags to another branch; run a stocktake for one aisle.

## Procurement officer

- **Suppliers** and their products and prices.
- **Purchase requests** from branches, then **purchase orders**. Orders above the approval threshold wait for a second person.
- Follow up partly received orders; short-close or cancel what will not come.

## Accountant

- **Automatic postings:** sales, payments, stock and supplier bills post to the books by themselves. Check **Automatic postings** daily: anything waiting shows the reason.
- **Journals, expenses and payments:** enter manual journals; void with a reversal, never by editing.
- **Customers' credit:** limits, terms and holds, always with a reason.
- **Supplier invoices:** match them to the order and the goods received (three-way match).
- **Month end:** run the reconciliations (stock, tills, online, deliveries), review the trial balance, then close the month. A closed month can be reopened; a locked one cannot.
- **Payroll records:** work out the month. The owner approves it. These are records, not statutory payroll and not a WPS file.

## HR manager

- **Employees:** add people, move them between branches, record leavers. You see personal details but not pay.
- **Leave:** approve or refuse requests from the branches, with a reason.

## Owner

- **Dashboards and reports** for the whole business; export to CSV, XLSX or PDF.
- **Approvals:** large purchase orders, payroll, stock adjustments.
- **Users and roles:** create logins and assign each person the role and the branch or warehouse they work in. Review the audit log regularly, especially refunds, overrides and role changes.
- **Store settings:** prices for the shop, delivery fees and areas, return window, open or close the shop.

## Delivery staff

- Open **Deliveries** on your phone to see today's assigned deliveries.
- Mark each one out for delivery, then delivered with the receiver's name and a photo, or failed with a reason.
