import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(!PASSWORD, "Set E2E_PASSWORD to the password used with seed_dev_data.");

const CEMENT_BARCODE = "6281000000011"; // CEM-OPC-50 in the seed data

async function signIn(page: Page, username: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
}

async function signOut(page: Page) {
  await page.goto("/erp");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/login/);
}

/** Whole cents from a "123.45" amount, so the test does its sums without floats. */
function cents(amount: string): number {
  const [whole, frac = ""] = amount.trim().split(".");
  return Number(whole) * 100 + Number(frac.padEnd(2, "0"));
}

function money(c: number): string {
  return `${Math.floor(c / 100)}.${String(c % 100).padStart(2, "0")}`;
}

async function approveAsManager(page: Page) {
  const dialog = page.getByRole("dialog", { name: "Manager approval" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Manager username").fill("doha.manager");
  await dialog.getByLabel("Manager password").fill(PASSWORD);
  await dialog.getByRole("button", { name: "Approve" }).click();
}

async function pay(page: Page, tendered?: string) {
  await page.getByRole("button", { name: "Pay", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Payment" });
  if (tendered) await dialog.getByLabel("Cash received", { exact: true }).fill(tendered);
  await dialog.getByRole("button", { name: "Add payment" }).click();
  await dialog.getByRole("button", { name: "Complete sale" }).click();
}

test("a scan into the wrong field still reaches the cart, and one bad line does not blank the cart", async ({ page }) => {
  await signIn(page, "doha.cashier");
  await page.goto("/pos");
  const scan = page.getByLabel("Scan or type barcode, SKU or name");
  const openHeading = page.getByRole("heading", { name: "Open a register" });
  await expect(openHeading.or(scan)).toBeVisible();
  if (await openHeading.isVisible()) {
    const register = page.getByLabel("Register", { exact: true });
    const doh1 = await register.locator("option", { hasText: "DOH-1" }).getAttribute("value");
    await register.selectOption(doh1!);
    await page.getByLabel("Opening float (cash in the drawer)").fill("0.00");
    await page.getByRole("button", { name: "Open register" }).click();
  }

  await scan.fill(CEMENT_BARCODE);
  await scan.press("Enter");
  await expect(page.getByTestId("scan-status")).toContainText("quantity 1");
  const qty = page.getByLabel("Quantity of CEM-OPC-50");

  // The scanner "types" the code into the focused quantity field and presses Enter.
  // The quantity keeps its value and the scan adds one more bag instead.
  await qty.click();
  await page.keyboard.type(CEMENT_BARCODE, { delay: 0 });
  await page.keyboard.press("Enter");
  await expect(qty).toHaveValue("2");
  await expect(page.getByTestId("scan-status")).toContainText("quantity 2");
  await expect(scan).toBeFocused();

  // A person still types a quantity normally, and a large one gets a warning.
  await qty.fill("1500");
  await expect(page.getByTestId("line-warning-CEM-OPC-50")).toBeVisible();
  await qty.fill("2");

  // A second item, then a half-typed quantity on the first: the other line keeps its
  // price, the total waits, and Pay is off.
  await scan.fill("SCR-4X40");
  await scan.press("Enter");
  await expect(page.getByTestId("line-total-SCR-4X40")).toHaveText(/^\d+\.\d{2}$/);
  await qty.fill("");
  await expect(page.getByTestId("cart-total")).toHaveText("—");
  await expect(page.getByTestId("cart-fix")).toBeVisible();
  await expect(page.getByTestId("line-total-SCR-4X40")).toHaveText(/^\d+\.\d{2}$/);
  await expect(page.getByRole("button", { name: "Pay", exact: true })).toBeDisabled();
  await qty.fill("2");
  await expect(page.getByTestId("cart-total")).toHaveText(/^\d+\.\d{2}$/);

  // Escape on the manager approval closes only the approval, not the payment.
  await page.getByLabel("Discount % for CEM-OPC-50").fill("30");
  await expect(page.getByText("Manager approval at payment")).toBeVisible();
  await page.getByRole("button", { name: "Pay", exact: true }).click();
  const payment = page.getByRole("dialog", { name: "Payment" });
  await payment.getByRole("button", { name: "Add payment" }).click();
  await payment.getByRole("button", { name: "Complete sale" }).click();
  await expect(page.getByRole("dialog", { name: "Manager approval" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Manager approval" })).toHaveCount(0);
  await expect(payment).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(payment).toHaveCount(0);
  await expect(scan).toBeFocused();

  await page.getByRole("button", { name: "Clear" }).click();
  await expect(page.getByTestId("cart-total")).toHaveText("0.00");
});

test("gate: open a register, scan, sell, take payment, print, refund and close", async ({ page }) => {
  // Count print requests instead of opening the browser's print dialog.
  await page.addInitScript(() => {
    (window as unknown as { printed: number }).printed = 0;
    window.print = () => {
      (window as unknown as { printed: number }).printed += 1;
    };
  });

  await signIn(page, "doha.cashier");
  await page.goto("/pos");
  // A till left open by an interrupted run is closed first.
  const closeButton = page.getByRole("button", { name: "Close register" });
  await expect(page.getByRole("heading", { name: "Open a register" }).or(closeButton)).toBeVisible();
  if (await closeButton.isVisible()) {
    await page.getByRole("button", { name: "Close register" }).click();
    await page.getByLabel("Counted cash").fill("0.00");
    await page.getByRole("dialog").getByRole("button", { name: "Close register" }).click();
    await expect(page.getByTestId("expected-cash")).toBeVisible();
    await page.goto("/pos");
  }

  await expect(page.getByRole("heading", { name: "Open a register" })).toBeVisible();
  const register = page.getByLabel("Register", { exact: true });
  const doh1 = await register.locator("option", { hasText: "DOH-1" }).getAttribute("value");
  await register.selectOption(doh1!);
  await page.getByLabel("Opening float (cash in the drawer)").fill("200.00");
  await page.getByRole("button", { name: "Open register" }).click();

  // Scan a barcode twice: the scanner types the code and presses Enter.
  const scan = page.getByLabel("Scan or type barcode, SKU or name");
  await scan.fill(CEMENT_BARCODE);
  await scan.press("Enter");
  await expect(page.getByRole("listitem", { name: "CEM-OPC-50" })).toBeVisible();
  await expect(page.getByTestId("cart-total")).toHaveText(/^(?!0\.00$)\d+\.\d{2}$/); // "—" while pricing
  const oneBag = await page.getByTestId("cart-total").innerText();
  await scan.fill(CEMENT_BARCODE);
  await scan.press("Enter");
  await expect(page.getByLabel("Quantity of CEM-OPC-50")).toHaveValue("2");
  await expect(page.getByTestId("cart-total")).toHaveText(money(cents(oneBag) * 2));
  const firstTotal = await page.getByTestId("cart-total").innerText();

  // Cash with change.
  await pay(page, money(cents(firstTotal) + 1000));
  await expect(page.getByTestId("sale-number")).toHaveText(/^INV-DOH-\d{6}$/);
  const invoice = await page.getByTestId("sale-number").innerText();
  await expect(page.getByTestId("change-due")).toHaveText("10.00");

  // The receipt prints on 80 mm paper.
  await page.getByRole("link", { name: "Print receipt" }).click();
  await expect(page.getByTestId("receipt-number")).toHaveText(invoice);
  await expect(page.getByTestId("receipt-total")).toContainText(firstTotal);
  await page.getByRole("button", { name: "Print" }).click();
  expect(await page.evaluate(() => (window as unknown as { printed: number }).printed)).toBeGreaterThan(0);

  // A discount needs a manager: the cashier asks doha.manager at the till.
  await page.goto("/pos");
  await scan.fill("SCR-4X40");
  await scan.press("Enter");
  await expect(page.getByRole("listitem", { name: "SCR-4X40" })).toBeVisible();
  await page.getByLabel("Quantity of SCR-4X40").fill("100");
  await page.getByLabel("Discount % for SCR-4X40").fill("10");
  // Wait for the server's quote of the discounted line before reading the total.
  await expect(page.getByRole("button", { name: "Pay", exact: true })).toBeEnabled();
  await expect(page.getByText(/^−(?!0\.00)\d+\.\d{2}$/)).toBeVisible();
  const secondTotal = await page.getByTestId("cart-total").innerText();
  await pay(page);
  await approveAsManager(page);
  await expect(page.getByTestId("sale-number")).toHaveText(/^INV-DOH-\d{6}$/);
  await page.getByRole("button", { name: "New sale" }).click();

  // Refund one bag of the first sale; refunds need a manager too.
  await page.getByRole("button", { name: "Return" }).click();
  const ret = page.getByRole("dialog", { name: "Return and refund" });
  await ret.getByLabel("Receipt number").fill(invoice);
  await ret.getByRole("button", { name: "Find sale" }).click();
  await ret.getByLabel("Return quantity for CEM-OPC-50").fill("1");
  await ret.getByLabel("Reason").fill("Bag not needed");
  await ret.getByLabel("Refund by").selectOption("cash");
  await ret.getByRole("button", { name: "Refund" }).click();
  await approveAsManager(page);
  await expect(ret.getByText("Refund recorded")).toBeVisible();
  const refund = (await ret.getByText(/^Refund \d+\.\d{2} by/).innerText()).match(/Refund (\d+\.\d{2})/)![1];
  expect(cents(refund) * 2).toBe(cents(firstTotal)); // half of two bags
  await ret.getByRole("button", { name: "Done" }).click();

  // Close: expected = float + cash sales − cash refunds. The cashier counts 1.00 short.
  const expected = 20000 + cents(firstTotal) + cents(secondTotal) - cents(refund);
  await page.getByRole("button", { name: "Close register" }).click();
  await page.getByLabel("Counted cash").fill(money(expected - 100));
  await page.getByRole("dialog", { name: "Close register" }).getByRole("button", { name: "Close register" }).click();
  await expect(page.getByTestId("expected-cash")).toHaveText(money(expected));
  await expect(page.getByTestId("counted-cash")).toHaveText(money(expected - 100));
  await expect(page.getByTestId("cash-difference")).toHaveText("-1.00");

  // Cashiers see the tills but cannot add or change them.
  await page.goto("/erp/registers");
  await expect(page.getByRole("heading", { name: "Registers" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add register" })).toHaveCount(0);
  await signOut(page);

  // The manager finds the sale in the ERP.
  await signIn(page, "doha.manager");
  await page.goto("/erp/sales");
  await expect(page.getByRole("link", { name: invoice })).toBeVisible();
});
