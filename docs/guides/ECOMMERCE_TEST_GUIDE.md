# Online shop: test guide for the testing team

This guide tells testers how to test the customer-facing online shop and the staff steps that finish an online order. It covers:
- environments, accounts and test data;
- the rules the system must enforce;
- test cases with expected results;
- how to report a defect.

The staff side of each flow is described in [ERP_STAFF_GUIDE.md](ERP_STAFF_GUIDE.md), Parts 4 and 5.

> Written in December 2026 against the development stack with the seeded data. If the seed changes, update [section 3](#3-test-data).

---

## Contents

1. [Environment and access](#1-environment-and-access)
2. [Accounts](#2-accounts)
3. [Test data](#3-test-data)
4. [Rules the shop must enforce](#4-rules-the-shop-must-enforce)
5. [Test cases](#5-test-cases)
   - [5.1 Navigation, language and layout](#51-navigation-language-and-layout)
   - [5.2 Search and suggestions](#52-search-and-suggestions)
   - [5.3 Browsing, filtering and sorting](#53-browsing-filtering-and-sorting)
   - [5.4 Product page](#54-product-page)
   - [5.5 Cart](#55-cart)
   - [5.6 Checkout](#56-checkout)
   - [5.7 Sandbox payment](#57-sandbox-payment)
   - [5.8 Order page and tracking](#58-order-page-and-tracking)
   - [5.9 Accounts](#59-accounts)
   - [5.10 Buy again and quick order](#510-buy-again-and-quick-order)
   - [5.11 Recommendations and recently viewed](#511-recommendations-and-recently-viewed)
   - [5.12 Staff side: pickup, delivery, cancel, refund, return](#512-staff-side-pickup-delivery-cancel-refund-return)
   - [5.13 Store settings](#513-store-settings)
   - [5.14 Security and abuse](#514-security-and-abuse)
   - [5.15 Accessibility](#515-accessibility)
   - [5.16 SEO](#516-seo)
6. [Smoke test (15 minutes)](#6-smoke-test-15-minutes)
7. [Automated tests](#7-automated-tests)
8. [Reporting a defect](#8-reporting-a-defect)
9. [Known limits](#9-known-limits)

---

## 1. Environment and access

| What | Address (development) |
|---|---|
| Shop, English | http://localhost:3010/en |
| Shop, Arabic (right to left) | http://localhost:3010/ar |
| Staff sign-in | http://localhost:3010/login |
| ERP | http://localhost:3010/erp |
| Till | http://localhost:3010/pos |
| API (through the same-origin proxy) | http://localhost:3010/api/v1/… |
| Sandbox payment page | http://localhost:3010/sandbox-pay/<ref> (reached from checkout) |

### Starting the stack

Run these from the repository root:

```powershell
make up
```

```powershell
make seed
```

`make seed` needs `DEV_SEED_PASSWORD` set in `.env`. **The seed password is not written in any document.** Ask the environment owner for it, and never paste it into a defect report.

- **Emails:** in development, emails such as order placed, paid, ready, scheduled and refunded are **printed to the backend log**, not sent. Read them with:

```powershell
docker logs jhenaidah-erp-backend-1 --tail 200
```

- **Background jobs:** unpaid orders expire, and posting and emails run, through Celery. Make sure the worker and the beat scheduler are running (`make ps`). The expiry job runs every minute.
- **Fresh data:** to start clean, recreate the database and run `make seed` again. The seed can be run twice safely.

### Browsers and sizes

| Priority | Browser and size |
|---|---|
| Must | Chrome (latest) at 1280 × 800 and at 390 × 844 (phone) |
| Must | Safari on iOS (latest) or Safari's responsive mode at 375 × 812 |
| Should | Firefox (latest) and Edge (latest) at 1280 × 800 |
| Should | Tablet 768 × 1024 |

Run every flow in **English and Arabic** at least once.

---

## 2. Accounts

### Shop accounts (customers)

| Account | Purpose |
|---|---|
| Guest (no account) | Most flows; guest checkout is on by default |
| `alnoor@example.com` | Business account linked to **Al Noor Contracting**, which gets business prices. Password: same seed password |
| New accounts you register | Use `qa+<anything>@example.com` addresses |

### Staff accounts (ERP)

All staff accounts use the seed password.

| Username | Role and scope | Use it to test |
|---|---|---|
| `owner` | Business Owner, organization | Store settings, all orders, reports |
| `doha.manager` | Branch Manager, Doha (DOH) | Mark ready, hand over, cancel, refund, returns |
| `doha.cashier` | Cashier, Doha | Mark ready and hand over; no refunds |
| `ind.manager` | Branch Manager, Industrial (IND) | Cross-branch denial checks |
| `central.store` | Warehouse Supervisor, Central Warehouse | Pick lists, delivery planning |
| `driver1` | Delivery Staff, Doha (Rashid Khan) | My deliveries, proof of delivery |
| `accountant` | Accountant, organization | Checking postings after online sales |

---

## 3. Test data

Seeded catalogue as of December 2026. Prices are retail, in QAR.

| Product | Web address (slug) | SKU | Units and price | Stock label |
|---|---|---|---|---|
| Portland cement 50 kg | `portland-cement-50-kg` | `CEM-OPC-50` | bag 18.50 · t 370.00 | low stock |
| Floor tile 60x60 Beige | `floor-tile-60x60-beige` | `TILE-6060-BG` | m² 35.00 · box 49.50 | low stock |
| Cable 2.5 mm² red | `cable-25-mm2-red` | `CBL-2.5-RD` | m 2.75 · roll 260.00 | low stock |
| Emulsion paint white | `emulsion-paint-white` | `PNT-EMU-WHT` | l 12.00 | in stock |
| Wood screw 4x40 | `wood-screw-4x40` | `SCR-4X40` | pc 0.15 | in stock |
| PVC pipe 110 mm | `pvc-pipe-110-mm` | `PIPE-PVC-110` | m 14.00 | out of stock* |
| Steel rebar 12 mm x 12 m | `steel-rebar-12-mm-x-12-m` | `RB-12-12M` | kg 3.20 | out of stock* |
| Washed sand | `washed-sand` | (check the product page) | m³ 95.00 | out of stock* |

\* Stock labels depend on the **fulfilment warehouse**. They change as tests buy stock. Always check the label before a stock test. To refill stock, ask a stock user to post a purchase receipt or an adjustment in the ERP. Don't edit the database.

**Brands:**
- Ducab
- Jotun
- RAK Ceramics
- Cosmoplast
- Qatar National Cement
- Qatar Steel

**Categories:**
- Electrical
- Paint
- Tiles
- Plumbing
- Cement
- Steel
- Sand and aggregates
- Hardware

**Delivery zones.** A fee of 0 above the "free over" value is expected.

| Zone | Areas | Base fee | Free over | Heavy load above | Heavy-load fee |
|---|---|---|---|---|---|
| Doha city | Al Sadd, West Bay, Msheireb, Al Dafna | 30.00 | 1000.00 | 2000 kg | 50.00 |
| Al Rayyan | Al Rayyan, Muaither, Al Waab | 40.00 | 1500.00 | 2000 kg | 60.00 |
| Industrial Area | Streets 1 to 52 | 50.00 | never free | 3000 kg | 80.00 |
| Al Wakrah | Al Wakrah, Al Wukair | 45.00 | 1500.00 | 2000 kg | 60.00 |

**Item weights.** Use these for heavy-load tests: cement 50 kg a bag, tile 22 kg, paint 1.3 kg, PVC pipe 1.6 kg, screw 0.004 kg.
- Example: **41 bags of cement = 2050 kg**, which is over 2000 kg, so the heavy-load fee applies in Doha.

**Store settings (seeded):**
- open;
- guest checkout **on**;
- unpaid orders expire after **30 minutes**;
- pickup point **Doha Store Room**;
- contact +974 4400 0000 / shop@example.com.

---

## 4. Rules the shop must enforce

Every test case traces back to one of these rules. A failure against a rule is at least **Major** (see [section 8](#8-reporting-a-defect)).

| # | Rule |
|---|---|
| R1 | **The server sets every price.** The browser sends only items, units and quantities. A total changed in the browser is refused (`price_changed`) |
| R2 | **The cart is repriced and restocked on every read.** A price change or a stock-out after an item was added shows on the next view |
| R3 | **Stock is reserved at checkout** in the warehouse that will fulfil the order. Two shoppers can never both get the last unit |
| R4 | **Unpaid orders expire** after the payment time limit and release their stock. A payment arriving later is refunded automatically |
| R5 | **A checkout sent twice** (double-click, retry, back button) makes **one** order |
| R6 | **Order, payment and fulfilment** are three separate statuses, all shown to the customer |
| R7 | **Refunds never exceed** what is left of the payment. Returns never ask back more than was handed over |
| R8 | **Customers see only their own orders:** by account, or by order number **and** email for tracking |
| R9 | **Business accounts get business prices.** Guests and retail accounts get retail prices |
| R10 | **Every customer-facing string exists in English and Arabic.** Arabic pages are right to left |
| R11 | **Out-of-stock items** can't be ordered. Stock labels are words (in stock, low stock, out of stock), never exact quantities |
| R12 | **Quantities respect the unit:** whole-number units refuse decimals; each unit has its own number of decimal places |
| R13 | **Delivery fees** come from the zone: the base fee, free over the threshold, plus a heavy-load fee above the weight |
| R14 | **Payment details** never reach our system: the sandbox (and later a real provider) hosts the payment page |

---

## 5. Test cases

Format: **ID · Title**, followed by:
- **Steps**
- **Expected**
- **Rule** (where one applies)

Run each case in English unless it says Arabic, and repeat the key flows in Arabic.

### 5.1 Navigation, language and layout

**NAV-01 · Home page loads**
- **Steps:** open `/en`.
- **Expected:**
  - header with search, language switch, account and cart count;
  - category links;
  - product sections;
  - footer with contact details and a quick order link;
  - no console errors.

**NAV-02 · Language switch keeps the page**
- **Steps:**
  1. On a product page, switch to العربية.
  2. Switch back.
- **Expected:**
  - The URL changes `/en/…` ↔ `/ar/…` on the same product.
  - The Arabic layout is right to left: the logo is on the right, and arrows and chevrons are mirrored.
  - Every visible string is translated, with no English left on the Arabic page apart from brand names and SKUs.
- **Rule:** R10.

**NAV-03 · Unknown language or page**
- **Steps:** open `/fr` and `/en/p/does-not-exist`.
- **Expected:** a not-found page, not a crash.

**NAV-04 · Phone layout**
- **Steps:** at 390 px wide, visit home, a category, search, a product, the cart, checkout, the account page, track and quick order.
- **Expected:**
  - no sideways scrolling;
  - tap targets are at least about 44 px;
  - text is readable without zooming;
  - inputs don't zoom the page on focus (iOS).

**NAV-05 · Store closed**
- **Steps:**
  1. As `owner`, turn **Store open** off in ERP → Store settings.
  2. Visit the shop and try to check out.
  3. Turn it back on.
- **Expected:** the shop shows it is closed, and checkout is refused.

### 5.2 Search and suggestions

**SRCH-01 · Suggestions while typing**
- **Steps:** type `cem` in the header search.
- **Expected:**
  - Within about half a second a panel appears with matching products (Portland cement) and, where useful, matching categories.
  - The part you haven't typed yet is in bold.

**SRCH-02 · Keyboard use**
- **Steps:**
  1. Type `pai`.
  2. Use ↓ and ↑ to move, Enter to open, Esc to close.
- **Expected:**
  - The highlight moves.
  - Enter opens the highlighted product, or runs a search if nothing is highlighted.
  - Esc closes the panel and keeps the text.

**SRCH-03 · Recent searches**
- **Steps:**
  1. Search `tile`, then `cable`.
  2. Focus an empty search box.
- **Expected:**
  - Recent searches are listed, newest first.
  - Highlighting one copies it into the box.
  - Recent searches are stored in this browser only.

**SRCH-04 · Word order doesn't matter**
- **Steps:** search `white paint`.
- **Expected:** Emulsion paint white is found, even though the name says "paint white".

**SRCH-05 · Typo correction**
- **Steps:**
  1. Search `cemnt`.
  2. Search `paitn`.
- **Expected:**
  - Results for the corrected word appear, with a notice saying the search was corrected.
  - The suggestions panel offers "Did you mean …".

**SRCH-06 · SKU and barcode**
- **Steps:**
  1. Search `CEM-OPC-50`.
  2. Search `cem-opc-50`.
  3. Search a product barcode from the ERP product page.
- **Expected:** the exact product is found each time.

**SRCH-07 · Arabic search**
- **Steps:** on `/ar`, search an Arabic product name (copy it from the Arabic product page).
- **Expected:** the product is found, and the results page is right to left.

**SRCH-08 · No results**
- **Steps:** search `xyzxyz`.
- **Expected:**
  - a helpful empty state: no results, with a suggestion to check spelling or browse categories;
  - no error.

**SRCH-09 · Hostile input**
- **Steps:** search `<script>alert(1)</script>`, `' OR 1=1 --`, 300 characters of text, and emoji.
- **Expected:**
  - Text is shown as text.
  - No alert appears and no server error occurs.
  - The page stays usable.

**SRCH-10 · Relevance**
- **Steps:** search `paint`.
- **Expected:** products with "paint" in the name rank above those with it only in the description.

### 5.3 Browsing, filtering and sorting

**FILT-01 · Category page**
- **Steps:** open the Tiles category.
- **Expected:** only tile products, with a product count.

**FILT-02 · Brand filter, several at once**
- **Steps:**
  1. On the search page for an empty query, or a category with several brands, tick two brands.
- **Expected:**
  - Products from **either** brand are shown.
  - The URL holds `brand=A|B`.
  - An applied-filter chip appears for each brand, and removing a chip removes that filter.

**FILT-03 · Price range**
- **Steps:** set a minimum of 10 and a maximum of 40, then apply.
- **Expected:**
  - Only prices from 10 to 40 inclusive are shown.
  - A chip reads something like "10 – 40".
  - The URL holds `min_price` and `max_price`.

**FILT-04 · Invalid price range**
- **Steps:** enter letters, a negative number, or a minimum above the maximum.
- **Expected:** refused or ignored gracefully, with no server error and no blank page.

**FILT-05 · In stock only**
- **Steps:** tick **In stock only**.
- **Expected:**
  - Out-of-stock products disappear.
  - The count updates.
- **Rule:** R11.

**FILT-06 · Category facet on search**
- **Steps:** search `12` or another word that matches several categories, then choose a category.
- **Expected:** the results narrow to that category; the facet only appears on search pages.

**FILT-07 · Sorting**
- **Steps:** try each sort: best match (search only), name, price low→high, price high→low, newest.
- **Expected:**
  - The order is correct.
  - The URL holds `sort=`.
  - The sort survives a reload and the back button.

**FILT-08 · Filters survive navigation**
- **Steps:**
  1. Filter and sort.
  2. Open a product.
  3. Press back.
- **Expected:** the same filters, sort and page.

**FILT-09 · Phone filter panel**
- **Steps:** at 390 px, open **Filters (n)**, change filters, then tap **Show N products**.
- **Expected:**
  - The panel closes.
  - The count shown matches the results.
  - The "(n)" counts the active filters.

**FILT-10 · Paging**
- **Steps:**
  1. Go to page 2 of a long list, if there is one.
  2. Edit the URL to `page=999`.
- **Expected:** the last page shows, not an error.

**FILT-11 · Stale results while loading**
- **Steps:** change a filter on a slow connection (DevTools → Slow 3G).
- **Expected:**
  - The old results stay, dimmed, until the new ones arrive.
  - There is no blank flash.

### 5.4 Product page

**PROD-01 · Content**
- **Steps:** open Portland cement.
- **Expected:**
  - name, brand and category;
  - images or a placeholder;
  - price per unit;
  - stock label;
  - unit choice;
  - quantity;
  - Add to cart;
  - specifications;
  - description;
  - breadcrumbs.

**PROD-02 · Unit switch changes price**
- **Steps:**
  1. Switch the unit from bag to t.
  2. On the tile, switch from m² to box.
- **Expected:**
  - Cement: 18.50 / bag → 370.00 / t.
  - Tile: 35.00 / m² → 49.50 / box.
  - The price shown always matches the unit.
- **Rule:** R1.

**PROD-03 · Quantity rules**
- **Steps:** enter 0, −1, 1.5 bags, 2.5 t, and 1000000.
- **Expected:**
  - 0 and negative quantities are refused.
  - 1.5 bags is refused, because bags are whole.
  - Decimal tonnes are accepted only up to the unit's allowed decimals.
  - A huge quantity is refused or warned about.
- **Rule:** R12.

**PROD-04 · Add to cart feedback**
- **Steps:** press **Add to cart**.
- **Expected:**
  - The button shows "Adding…", then "Added" with a tick for about 1.5 s.
  - The header cart count bumps.
  - A screen reader announces the change.

**PROD-05 · Out of stock**
- **Steps:** open an out-of-stock product.
- **Expected:**
  - It is marked out of stock.
  - Add to cart is disabled, or refused with a clear message.
- **Rule:** R11.

**PROD-06 · Not sold online**
- **Steps:**
  1. In the ERP, untick **Sell in the online store** on a product.
  2. Open its shop address.
  3. Tick it again afterwards.
- **Expected:**
  - The product page is not found.
  - The product disappears from lists, search and suggestions.

### 5.5 Cart

**CART-01 · Lines and totals**
- **Steps:** add 2 bags of cement and 3 l of paint.
- **Expected:** the subtotal is 2 × 18.50 + 3 × 12.00 = **73.00**, and each line shows its price, unit and line total.
- **Rule:** R1.

**CART-02 · Change quantity and unit**
- **Steps:** change the quantity, then change the unit on a line.
- **Expected:**
  - The totals update from the server.
  - Invalid quantities are refused as in PROD-03.

**CART-03 · Remove and undo**
- **Steps:**
  1. Remove a line.
  2. Press **Undo** within 5 s.
- **Expected:**
  - The line comes back with the same quantity and unit.
  - Without undo, it stays removed.

**CART-04 · Cart persists**
- **Steps:**
  1. Add items as a guest.
  2. Close the tab and reopen it.
- **Expected:** the cart is still there.

**CART-05 · Guest cart merges on sign-in**
- **Steps:**
  1. As a guest, add paint.
  2. Sign in as an account that already has cement in its cart.
- **Expected:** the cart holds both lines.

**CART-06 · Price changed since added**
- **Steps:**
  1. Add a product.
  2. As `owner`, change its retail price in ERP → Price lists.
  3. Reload the cart.
- **Expected:** the new price is shown.
- **Rule:** R2.

**CART-07 · Stock ran out since added**
- **Steps:**
  1. Add the last available units.
  2. Have another browser buy them, or adjust the stock down in the ERP.
  3. Reload the cart.
- **Expected:**
  - The line is flagged as not available or short.
  - Checkout is blocked for that line.
- **Rule:** R2, R11.

**CART-08 · Empty cart**
- **Steps:** remove everything.
- **Expected:** an empty state with a way back to shopping; the checkout button is gone.

### 5.6 Checkout

**CHK-01 · Guest checkout, pickup**
- **Steps:**
  1. Cart with cement.
  2. Checkout → **Pickup** at Doha Store Room.
  3. Enter name, email and phone.
  4. Place the order.
- **Expected:**
  - The order is created as `WEB-000xxx` with status Waiting for payment.
  - You are sent to the sandbox payment page.
  - No delivery fee is charged.

**CHK-02 · Guest checkout, delivery**
- **Steps:** choose **Delivery**, zone **Doha city**, enter an address, and place the order with a subtotal under 1000.
- **Expected:**
  - A delivery fee of **30.00** is added.
  - Total = subtotal + 30.00.
- **Rule:** R13.

**CHK-03 · Free delivery threshold**
- **Steps:** in Doha city, use a subtotal ≥ 1000.00, for example 4 rolls of cable (1040.00).
- **Expected:** the delivery fee is **0.00**.
- **Rule:** R13.

**CHK-04 · Zone fees**
- **Steps:** switch the zone between Al Rayyan, Industrial Area and Al Wakrah.
- **Expected:**
  - The fees are 40.00, 50.00 and 45.00.
  - The Industrial Area is never free, even above 1500.
- **Rule:** R13.

**CHK-05 · Heavy-load fee**
- **Steps:** use 41 bags of cement (2050 kg) to Doha city.
- **Expected:**
  - The subtotal is 758.50, under the 1000.00 threshold, so the 30.00 base fee is charged.
  - The heavy-load fee of **50.00** is added, for a fee of 80.00 and a total of **838.50**.
  - Check the total on the order page.
- **Rule:** R13.

**CHK-06 · Zone required**
- **Steps:** choose Delivery without a zone or address.
- **Expected:** the form shows errors, and the order is not placed.

**CHK-07 · Validation**
- **Steps:** use an empty name, a bad email, a phone with letters, or a very long address.
- **Expected:** field errors appear next to each field, in the current language.

**CHK-08 · Price changed during checkout**
- **Steps:**
  1. Open checkout.
  2. In another tab, as `owner`, change a price in the cart.
  3. Press Place order.
- **Expected:**
  - Refused with a "prices changed" message showing the new total.
  - No order is created until you confirm again.
- **Rule:** R1.

**CHK-09 · Double submit**
- **Steps:**
  1. Double-click **Place order** quickly.
  2. Separately, place an order, press back, and press it again.
- **Expected:**
  - Exactly **one** order is created.
  - Check ERP → Online orders.
- **Rule:** R5.

**CHK-10 · Last unit race**
- **Steps:**
  1. Bring an item down to 1 available.
  2. In two browsers, put 1 in the cart and press Place order at the same time.
- **Expected:**
  - One order succeeds.
  - The other is refused for stock.
- **Rule:** R3.

**CHK-11 · Guest checkout off**
- **Steps:**
  1. As `owner`, turn off **Allow guest checkout**.
  2. Try to check out as a guest.
  3. Turn it back on.
- **Expected:** you are asked to sign in or register, and no order is created.

**CHK-12 · Arabic checkout**
- **Steps:** repeat CHK-01 and CHK-02 on `/ar`.
- **Expected:**
  - Everything is translated and laid out right to left.
  - Zone names and areas are in Arabic.
  - Numbers and prices are formatted consistently.
- **Rule:** R10.

### 5.7 Sandbox payment

The sandbox page is a **test stand-in for a real payment provider**. It shows the merchant, order number and amount, with two buttons: **Pay (test)** and **Decline**. Never enter real card details anywhere.

**PAY-01 · Pay**
- **Steps:** on the sandbox page, press **Pay (test)**.
- **Expected:**
  - You return to the order page.
  - The statuses are Order **Confirmed** and Payment **Paid**.
  - The "paid" email appears in the backend log.
- **Rule:** R6.

**PAY-02 · Amount matches**
- **Steps:** compare the sandbox amount with the checkout total.
- **Expected:** they are identical, in QAR.

**PAY-03 · Decline then retry**
- **Steps:**
  1. Press **Decline**.
  2. On the order page, press **Pay now** and pay.
- **Expected:**
  - After the decline the order stays Waiting for payment, with a message.
  - The retry succeeds, with one payment recorded.

**PAY-04 · Reuse a payment link**
- **Steps:** after paying, reopen the same sandbox address.
- **Expected:** "This payment is already succeeded" (or similar), with no second charge.
- **Rule:** R5.

**PAY-05 · Expiry**
- **Steps:**
  1. Place an order and don't pay.
  2. Wait past the time limit, which is 30 minutes by default. Ask the owner to lower **Payment time limit** temporarily to speed this up.
- **Expected:**
  - The order becomes **Expired**.
  - Its stock is available again.
  - **Pay now** is gone.
- **Rule:** R4.

**PAY-06 · Late payment after cancel or expiry**
- **Steps:**
  1. Open the sandbox page for an order.
  2. Cancel the order in another tab, or let it expire.
  3. Press **Pay (test)**.
- **Expected:**
  - The payment is refunded automatically.
  - The order stays cancelled or expired, and the payment shows as refunded.
- **Rule:** R4.

### 5.8 Order page and tracking

**ORD-01 · Three statuses**
- **Steps:** open a paid pickup order.
- **Expected:**
  - Order, payment and fulfilment statuses are shown separately.
  - The items and totals are listed, with the payments and any refunds.
- **Rule:** R6.

**ORD-02 · Cancel by customer**
- **Steps:** on an unpaid order, press **Cancel** and confirm.
- **Expected:** the order is Cancelled, the stock is released, and **Pay now** is gone.

**ORD-03 · Track an order**
- **Steps:** at `/en/track`, enter an order number and the email used.
- **Expected:** the order opens.
- **Rule:** R8.

**ORD-04 · Track with the wrong email**
- **Steps:** enter a correct number with a wrong email, then a wrong number.
- **Expected:**
  - A generic "not found" both times.
  - The page never says whether the number exists.
- **Rule:** R8.

**ORD-05 · Delivery timeline**
- **Steps:** follow a delivery order through the staff steps in 5.12.
- **Expected:**
  - The order page shows the delivery's status changes: scheduled, on its way (with the driver), delivered or failed.
  - The matching emails appear in the backend log, in the order's language.

### 5.9 Accounts

**ACC-01 · Register**
- **Steps:** at `/en/account`, register with name, `qa+1@example.com`, phone and a password.
- **Expected:** you are signed in, and the account page shows your details and no orders.

**ACC-02 · Duplicate email**
- **Steps:** register again with the same email.
- **Expected:** a clear refusal, with no second account.

**ACC-03 · Weak password**
- **Steps:** use a short or common password.
- **Expected:** refused, with a reason.

**ACC-04 · Sign in, sign out**
- **Steps:**
  1. Sign out, then sign in.
  2. Try a wrong password several times.
- **Expected:**
  - Wrong passwords give a generic error.
  - After many attempts, sign-in is rate limited for a while.

**ACC-05 · My orders**
- **Steps:**
  1. Place an order while signed in.
  2. Open the account page.
- **Expected:** the order is listed, and opens the order page.

**ACC-06 · Business prices**
- **Steps:**
  1. Note a product's price as a guest.
  2. Sign in as `alnoor@example.com`.
- **Expected:**
  - The shop says business prices apply.
  - Prices where Al Noor has lists differ from retail.
  - Signing out returns retail prices.
- **Rule:** R9.

**ACC-07 · Staff login is separate**
- **Steps:** try to sign in to the shop with a staff username, and to `/login` with a shop email.
- **Expected:** both are refused; the shop and staff accounts are separate.

### 5.10 Buy again and quick order

**BUY-01 · Buy again list**
- **Steps:**
  1. As a signed-in account with at least one **paid** order, open the account page.
- **Expected:**
  - **Buy again** lists the items with the last quantity, last order date, today's price and stock label.
  - Unpaid, cancelled and expired orders don't count.

**BUY-02 · Add from buy again**
- **Steps:**
  1. Change a quantity and press **Add**.
  2. Press **Add all in stock**.
- **Expected:**
  - The cart gets those lines.
  - Out-of-stock items are skipped.

**BUY-03 · Buy again on home**
- **Steps:** while signed in, open the home page.
- **Expected:** a row of up to 8 buy-again items. Guests don't see it.

**BUY-04 · Buy again for guests**
- **Steps:** as a guest, request `/api/v1/shop/buy-again/`.
- **Expected:** 403 `not_signed_in`.

**QO-01 · Quick order, good lines**
- **Steps:** at `/en/quick-order`, paste:
  ```
  CEM-OPC-50 10
  PNT-EMU-WHT, 4
  TILE-6060-BG 2 box
  ```
  Then check it.
- **Expected:**
  - All three are ready, with prices; the tile is in boxes.
  - **Add 3 to cart** adds them.

**QO-02 · Quick order, bad lines**
- **Steps:** paste `NOPE-1 2`, `CEM-OPC-50 1.5`, `CEM-OPC-50 2 roll` and `CEM-OPC-50 0`.
- **Expected:**
  - Each line gets a clear reason: unknown code, invalid quantity, unit not sold (listing the units it comes in), or invalid quantity.
  - Only the ready lines are added.
  - The lines that need fixing stay in the box.

**QO-03 · Separators and digits**
- **Steps:**
  1. Use tabs, semicolons and lower-case SKUs.
  2. On `/ar`, use Arabic digits (`CEM-OPC-50 ١٠`).
- **Expected:** all are read correctly.

**QO-04 · Limits**
- **Steps:**
  1. Paste 101 lines.
  2. Send more than 30 checks in a minute.
- **Expected:**
  - Over 100 lines is refused with a message.
  - The rate limit gives a "too many requests" message.

**QO-05 · Not sold online**
- **Steps:** use the SKU of a product not sold online.
- **Expected:** "not sold online", with no other details about the product.

### 5.11 Recommendations and recently viewed

**REC-01 · Product page**
- **Steps:** open cement.
- **Expected:**
  - "Often bought together" (when there are past orders) and "You may also like" sections.
  - The product itself is never recommended.
  - Only products sold online are shown, and none appears twice.

**REC-02 · Cart**
- **Steps:** open the cart with items.
- **Expected:**
  - "Recommended for your order" shows.
  - Products already in the cart are not shown.

**REC-03 · Recently viewed**
- **Steps:**
  1. View three products.
  2. Go to the home page.
- **Expected:**
  - "Recently viewed" lists them, newest first.
  - The list is stored in this browser only and keeps no prices: prices shown are fetched fresh.

### 5.12 Staff side: pickup, delivery, cancel, refund, return

**STF-01 · Pickup**
- **Steps:**
  1. Place and pay a pickup order.
  2. As `doha.manager` or `doha.cashier`, open ERP → Online orders → the order.
  3. Press **Mark ready for pickup**.
  4. Press **Hand over to customer**.
- **Expected:**
  - The customer sees Ready for pickup, then Completed / Handed over.
  - Stock is issued at hand-over.
  - The emails appear in the log.

**STF-02 · Delivery end to end**
- **Steps:**
  1. Place and pay a delivery order (Doha city).
  2. As `central.store` or `doha.manager`, create and confirm a pick list in ERP → Deliveries.
  3. Plan and schedule it with driver Rashid Khan and a vehicle.
  4. As `driver1`, open **My deliveries**, dispatch it, then confirm with a recipient name and a drawn signature.
- **Expected:**
  - The customer page shows scheduled → on its way → delivered.
  - The order completes.
  - A proof file is stored.
- **Rule:** R6.

**STF-03 · Failed delivery**
- **Steps:**
  1. In STF-02, mark **failed** with a reason.
  2. Reschedule it, then deliver it.
- **Expected:** the failure email appears, and the second attempt is recorded in the history.

**STF-04 · Partial delivery**
- **Steps:** have the customer accept fewer goods than were sent.
- **Expected:**
  - The order is Partly delivered.
  - The rest stays open for a later delivery.

**STF-05 · Refund**
- **Steps:** as `doha.manager`, refund a paid order.
- **Expected:**
  - The payment shows Refund in progress → Refunded, and the order is cancelled.
  - The customer sees it, and the refund email appears in the log.
  - A second refund is refused once the payment is fully refunded.
- **Rule:** R7.

**STF-06 · Refund permission**
- **Steps:** as `doha.cashier`, try to refund.
- **Expected:** no refund action is offered, or it is refused.

**STF-07 · Other branch**
- **Steps:** as `ind.manager`, open a Doha order's ERP address directly.
- **Expected:** not found or refused.

**STF-08 · Online return**
- **Steps:**
  1. On a completed pickup order, press **Start a return**.
  2. Authorise it as `doha.manager`.
  3. Receive it with a stock role.
  4. Inspect it: back to stock.
  5. Refund it.
- **Expected:**
  - The refund equals the value received.
  - The goods sit in quarantine until inspected.
  - Asking to return more than was handed over is refused.
- **Rule:** R7.

### 5.13 Store settings

**SET-01 · Settings take effect**
- **Steps:** as `owner`, change the contact phone and the payment time limit.
- **Expected:**
  - The shop footer shows the new phone.
  - New orders use the new time limit.
  - Restore the original values afterwards.

**SET-02 · Permission**
- **Steps:** as `doha.manager`, open `/erp/store-settings`.
- **Expected:** not available. Only organization-wide owners and general managers can change it.

### 5.14 Security and abuse

**SEC-01 · Tampered price**
- **Steps:**
  1. In DevTools, change the price or total in a cart or checkout request (`PUT /api/v1/shop/cart/`, `POST /api/v1/shop/checkout/`).
- **Expected:**
  - A unit price sent by the browser is ignored.
  - A changed `expected_total` gives 409 `price_changed`.
- **Rule:** R1.

**SEC-02 · Other people's orders**
- **Steps:**
  1. While signed in, open `/en/orders/<another customer's number>`.
  2. Call the order API with a different email.
- **Expected:** not found.
- **Rule:** R8.

**SEC-03 · Staff API without sign-in**
- **Steps:** as a guest, open `/api/v1/products/` and `/api/v1/online-orders/`.
- **Expected:** 403. Only `/api/v1/shop/…` is public.

**SEC-04 · Forged webhook**
- **Steps:** send a POST to `/api/v1/payments/webhooks/sandbox/` with a made-up body and no valid signature.
- **Expected:** refused, with no change to any order.

**SEC-05 · Rate limits**
- **Steps:**
  1. Make more than 30 checkouts a minute.
  2. Make more than 10 sign-ins a minute.
- **Expected:** "too many requests", and the service stays up.

**SEC-06 · Injection in text fields**
- **Steps:** put HTML or script in the name, address and notes at checkout.
- **Expected:**
  - It is stored and shown as plain text in the shop, the ERP and the emails.
  - Nothing runs.

**SEC-07 · No card data**
- **Steps:** look through the checkout and order pages.
- **Expected:**
  - Nothing asks for a card number on our pages.
  - Payment happens only on the provider's page.
- **Rule:** R14.

### 5.15 Accessibility

**A11Y-01 · Keyboard only**
- **Steps:** complete search → product → add to cart → checkout → pay using only the keyboard.
- **Expected:**
  - Everything can be reached.
  - Focus is always visible.
  - Dialogs and panels trap focus and give it back when they close.

**A11Y-02 · Screen reader**
- **Steps:** use NVDA (Windows) or VoiceOver (macOS/iOS) on the product page, the cart and checkout.
- **Expected:**
  - Buttons and fields have names.
  - Errors are read out.
  - "Added to cart" and cart changes are announced.

**A11Y-03 · Zoom and contrast**
- **Steps:** zoom to 200 %, and check text contrast.
- **Expected:**
  - Nothing overlaps or gets cut off.
  - Text contrast is at least 4.5 : 1.

**A11Y-04 · Reduced motion**
- **Steps:** turn on "reduce motion" in the operating system.
- **Expected:** the cart bump and other animations are reduced or removed.

### 5.16 SEO

**SEO-01 · Metadata**
- **Steps:** view the source of a product page.
- **Expected:**
  - a title and description;
  - a canonical link and the `en`/`ar` alternates;
  - schema.org `Product` data with price and availability.

**SEO-02 · Sitemap and robots**
- **Steps:** open `/sitemap.xml` and `/robots.txt`.
- **Expected:**
  - The sitemap lists the home, category and product pages in both languages, with no ERP, POS or API addresses.
  - Robots allows the shop. It disallows `/erp`, `/pos`, `/api/`, `/login`, `/reset-password`, `/status` and `/sandbox-pay`, and the private or duplicate shop pages: cart, checkout, account, orders, search and track, in both languages.
  - Every address in the sitemap and robots uses the **public site address** of the environment under test. In development on 3010 the sitemap currently shows `http://localhost:3000`, which comes from the `FRONTEND_URL` setting. Check this value on staging and production.

---

## 6. Smoke test (15 minutes)

Run this after every deployment, in English, then repeat steps 1–5 in Arabic:

1. The home page loads; search `cem` shows suggestions. (NAV-01, SRCH-01)
2. Open cement and switch the unit to t: the price is 370.00. (PROD-02)
3. Add 2 bags: the cart total is 37.00. (CART-01)
4. Check out for delivery to Doha city: the total is 67.00. (CHK-02)
5. Pay on the sandbox page: the order is Confirmed and Paid. (PAY-01)
6. Track the order by number and email. (ORD-03)
7. As `doha.manager`, refund the order: the customer sees it Refunded. (STF-05)
8. Run quick order with `CEM-OPC-50 1`: one ready line. (QO-01)

---

## 7. Automated tests

Developers run these. Testers can run them to check a build.

| Suite | Command | Covers |
|---|---|---|
| Backend unit and integration | `make backend-check` | Pricing, stock reservation races, webhooks, refunds, search, buy again, quick order, recommendations |
| Frontend unit | `make frontend-check` | Translations complete in both languages, cart helpers, URL state, quick-order parsing |
| Browser (Playwright) | `make e2e` (after `make seed`) | `frontend/e2e/shop.spec.ts`: a guest buys in English with delivery and the manager refunds; an Arabic pickup with a declined then successful payment; a business account sign-in; online returns. `delivery.spec.ts`: pick, schedule, dispatch, deliver with proof |

A manual test is still needed for:
- real devices;
- screen readers;
- Arabic language quality, which needs a native-speaker review;
- anything involving email delivery.

---

## 8. Reporting a defect

**Severity**

| Level | Meaning | Examples |
|---|---|---|
| Critical | Money, stock or data is wrong, or a security rule is broken | Wrong total charged, double order, oversell, another customer's order visible |
| Major | A core flow is blocked or a rule (section 4) fails | Can't check out in Arabic, refund button missing for a manager |
| Minor | Works with a workaround, or a wrong message | A filter chip doesn't clear, untranslated error |
| Cosmetic | Visual only | Misaligned icon, spacing |

**Template**

```
Title: [Area] Short description (e.g. [Checkout] Heavy-load fee missing for 41 bags to Doha)
Test case: CHK-05
Severity: Major
Environment: localhost:3010, build/commit <hash>, Chrome 131, 390×844, Arabic
Account: guest / alnoor@example.com / doha.manager   (never write passwords)
Order / document numbers: WEB-000123
Steps:
  1. …
  2. …
Expected: …
Actual: …
Evidence: screenshot or recording; browser console errors; the X-Request-ID response header from the failing request (DevTools → Network)
```

The **X-Request-ID** lets a developer find the exact request in the server logs and the audit log. Always include it for server errors.

**Don't** put passwords, real customer data or real card numbers in a report.

---

## 9. Known limits

These are not defects. Don't raise them unless the behaviour changes.

- **Payments are sandbox only.** A real provider isn't connected yet.
- **Emails go to the backend log in development.** Delivery to real inboxes isn't tested here.
- **Arabic needs native review.** The translation is complete but needs a native-speaker review; raise wording issues as Minor.
- **Product images** are web addresses; uploads aren't supported yet.
- **Not built yet:** saved lists and preferred delivery dates (planned).
- **Five backend tests also fail on the committed code.** They are four mail-outbox tests and one schema-access test, and they come from the development container's settings, not from shop behaviour.

---

*Keep this guide in step with the shop. When a flow, rule or seed value changes, update the matching test case. Related: [ERP_STAFF_GUIDE.md](ERP_STAFF_GUIDE.md), `docs/development/IMPLEMENTATION_STATUS.md`, `frontend/e2e/shop.spec.ts`.*
