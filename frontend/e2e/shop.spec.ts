import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(!PASSWORD, "Set E2E_PASSWORD to the password used with seed_dev_data.");

/** Whole cents from "QAR 18.50" or "18.50 ر.ق", so the test does its sums without floats. */
function cents(text: string): number {
  const match = /(\d+)\.(\d{2})/.exec(text);
  if (!match) throw new Error(`No amount in ${text}`);
  return Number(match[1]) * 100 + Number(match[2]);
}

function unique(prefix: string): string {
  return `${prefix}.${Date.now()}@example.com`;
}

async function staffSignIn(page: Page, username: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
}

async function addToCart(page: Page, lang: "en" | "ar", search: string, productName: string, quantity: string) {
  await page.goto(`/${lang}`);
  const box = page.getByRole("combobox");
  await box.fill(search);
  await box.press("Enter");
  await expect(page).toHaveURL(/\/search\?q=/);
  // Pages navigated away from stay in the DOM, hidden, so pick the visible result.
  await page.getByRole("link", { name: new RegExp(productName) }).filter({ visible: true }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: productName })).toBeVisible();
  await page.getByLabel(lang === "ar" ? "الكمية" : "Quantity", { exact: true }).fill(quantity);
  await page.getByRole("button", { name: lang === "ar" ? "أضف إلى السلة" : "Add to cart" }).click();
  await expect(page.getByText(lang === "ar" ? "تمت الإضافة إلى سلتك." : "Added to your cart.")).toBeVisible();
}

test("gate: a guest buys online with the sandbox, a manager refunds, the customer sees it", async ({ page }) => {
  const email = unique("guest");

  // Browse in English: search, open the product and add two bags.
  await addToCart(page, "en", "cement", "Portland cement 50 kg", "2");
  const unitPrice = cents(await page.getByTestId("product-price").innerText());
  await expect(page.getByTestId("cart-count")).toHaveText("1");

  // The cart is priced by the server.
  await page.getByRole("link", { name: "View cart" }).click();
  await expect(page.getByTestId("cart-subtotal")).toHaveText(/QAR \d+\.\d{2}/);
  expect(cents(await page.getByTestId("cart-subtotal").innerText())).toBe(unitPrice * 2);

  // Checkout as a guest, delivered: the fee is added to the total.
  await page.getByRole("link", { name: "Checkout" }).click();
  await expect(page.getByRole("heading", { name: "Checkout" })).toBeVisible();
  await page.getByRole("radio", { name: /^Delivery/ }).check();
  await page.getByLabel("Full name").fill("Guest Buyer");
  await page.getByLabel("Mobile number").fill("+974 5555 0101");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Area").fill("Al Sadd");
  await page.getByLabel("Street").fill("Street 850");
  await page.getByLabel("Building or villa").fill("Villa 12");
  await expect(page.getByTestId("checkout-total")).toHaveText(/QAR/);
  const total = cents(await page.getByTestId("checkout-total").innerText());
  expect(total).toBe(unitPrice * 2 + 3000); // 30.00 delivery below the free-delivery threshold
  await page.getByRole("button", { name: "Place order and pay" }).click();

  // The sandbox payment page shows the server's amount; approve it.
  await expect(page).toHaveURL(/\/sandbox-pay\//);
  expect(cents(await page.getByTestId("sandbox-amount").innerText())).toBe(total);
  await page.getByRole("button", { name: "Pay (test)" }).click();

  // Back in the store: confirmed and paid.
  await expect(page).toHaveURL(/\/en\/orders\/WEB-\d{6}\?key=/);
  const orderUrl = page.url();
  const number = (await page.getByTestId("order-number").innerText()).trim();
  await expect(page.getByText("Thank you. Your payment was received")).toBeVisible();
  const status = page.getByTestId("order-status");
  await expect(status.getByText("Confirmed")).toBeVisible();
  await expect(status.getByText("Paid")).toBeVisible();
  await expect(page.getByTestId("cart-count")).toHaveText("0");

  // The order can also be found with its number and email.
  await page.goto("/en/track");
  await page.getByLabel("Order number").fill(number);
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Find my order" }).click();
  await expect(page.getByTestId("order-number")).toHaveText(number);

  // A branch manager refunds it in the ERP.
  await staffSignIn(page, "doha.manager");
  await page.goto("/erp/online-orders");
  await page.getByLabel("Order, name, phone or email").fill(number);
  await page.getByRole("link", { name: number }).click();
  await expect(page.getByRole("heading", { name: `Online order ${number}` })).toBeVisible();
  await page.getByRole("button", { name: "Refund payment" }).click();
  await page.getByLabel("Reason for the refund").fill("Customer changed their mind");
  await page.getByRole("button", { name: /^Refund QAR/ }).click();
  await expect(page.getByTestId("document-status").getByText("Refunded")).toBeVisible();
  expect(cents(await page.getByTestId("refunded-total").innerText())).toBe(total);

  // The customer's order page shows the refund.
  await page.goto(orderUrl);
  await expect(page.getByTestId("order-status").getByText("Refunded")).toBeVisible();
  await expect(page.getByTestId("order-status").getByText("Cancelled")).toBeVisible();
  await expect(page.getByTestId("order-refunds")).toContainText("Refunded");
});

test("Arabic checkout: a declined payment is retried, then the order is picked up", async ({ page }) => {
  await page.goto("/ar");
  await expect(page.locator('div[lang="ar"][dir="rtl"]')).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("كل ما يحتاجه مشروعك، في ساحة واحدة.");

  await addToCart(page, "ar", "PVC", "أنبوب بي في سي 110 مم", "3");
  await page.getByRole("link", { name: "عرض السلة" }).click();
  await expect(page.getByRole("heading", { name: "سلة التسوق" })).toBeVisible();
  await page.getByRole("link", { name: "إتمام الطلب" }).click();

  // Pickup from the Industrial Area yard, where the pipes are stocked.
  await page.getByLabel(/^استلام من الفرع/).check();
  await page.getByLabel("مكان الاستلام").selectOption({ label: "Industrial Area Yard" });
  await page.getByLabel("الاسم الكامل").fill("مشتري تجريبي");
  await page.getByLabel("رقم الجوال").fill("+974 5555 0202");
  await page.getByLabel("البريد الإلكتروني").fill(unique("arabic"));
  await expect(page.getByTestId("checkout-total")).toHaveText(/ر\.ق/);
  await page.getByRole("button", { name: "تأكيد الطلب والدفع" }).click();

  // Decline first.
  await expect(page).toHaveURL(/\/sandbox-pay\//);
  await page.getByRole("button", { name: "Decline" }).click();
  await expect(page).toHaveURL(/\/ar\/orders\/WEB-\d{6}/);
  const orderUrl = page.url();
  const number = (await page.getByTestId("order-number").innerText()).trim();
  await expect(page.getByText("لم تتم عملية الدفع. يمكنك المحاولة مرة أخرى.")).toBeVisible();
  await expect(page.getByTestId("order-status").getByText("بانتظار الدفع")).toBeVisible();

  // Retry and pay.
  await page.getByRole("button", { name: "ادفع الآن" }).click();
  await expect(page).toHaveURL(/\/sandbox-pay\//);
  await page.getByRole("button", { name: "Pay (test)" }).click();
  await expect(page.getByTestId("order-status").getByText("مؤكد")).toBeVisible();
  await expect(page.getByTestId("order-status").getByText("مدفوع")).toBeVisible();

  // The Industrial Area manager prepares it and hands it over.
  await staffSignIn(page, "ind.manager");
  await page.goto("/erp/online-orders");
  await page.getByLabel("Order, name, phone or email").fill(number);
  await page.getByRole("link", { name: number }).click();
  await page.getByRole("button", { name: "Mark ready for pickup" }).click();
  await expect(page.getByTestId("document-status").getByText("Ready for pickup")).toBeVisible();
  await page.getByRole("button", { name: "Hand over to customer" }).click();
  await expect(page.getByTestId("document-status").getByText("Handed over")).toBeVisible();

  // One pipe comes back cracked: asked, authorised, received into quarantine, inspected, refunded.
  const staffOrderUrl = page.url();
  await page.getByRole("button", { name: "Start a return" }).click();
  await page.getByLabel(/^Return quantity for /).fill("1");
  await page.getByLabel("Reason").selectOption("defective");
  await page.getByLabel("Note").fill("Cracked at one end");
  await page.getByRole("button", { name: "Ask for the return" }).click();
  await expect(page.getByRole("heading", { name: /^Return RMA-\d{6}$/ })).toBeVisible();
  const returnStatus = page.getByTestId("return-status").filter({ visible: true });
  await expect(returnStatus).toHaveText("Waiting for authorisation");
  await page.getByRole("button", { name: "Authorise" }).click();
  await page.getByRole("button", { name: "Authorise" }).last().click();
  await expect(returnStatus).toHaveText("Authorised, waiting for the goods");
  await page.getByRole("button", { name: "Goods received" }).click();
  await expect(returnStatus).toHaveText("Goods received");
  await expect(page.getByText("The goods are in quarantine")).toBeVisible();
  await expect(page.getByRole("button", { name: "Refund the customer" })).toHaveCount(0);
  await page.getByRole("button", { name: "Damaged" }).click();
  await page.getByRole("button", { name: "Refund the customer" }).click();
  await expect(returnStatus).toHaveText("Refunded");
  await expect(page.getByText(/^Refunded, /)).toBeVisible();
  await page.goto(staffOrderUrl);
  await expect(page.getByRole("link", { name: /^RMA-/ })).toBeVisible();

  await page.goto(orderUrl);
  await expect(page.getByTestId("order-status").getByText("مكتمل")).toBeVisible();
  await expect(page.getByTestId("order-status").getByText("تم التسليم")).toBeVisible();
});

test("a business account signs in and sees its own prices", async ({ page }) => {
  await page.goto("/en/account");
  await page.getByLabel("Email").first().fill("alnoor@example.com");
  await page.getByLabel("Password").first().fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Business prices apply to this account.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "My orders" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Create an account" })).toBeVisible();
});
