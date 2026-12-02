import {
  expect,
  test,
  type Browser,
  type Locator,
  type Page,
} from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(
  !PASSWORD,
  "Set E2E_PASSWORD to the password used with seed_dev_data.",
);
test.describe.configure({ mode: "serial" });
test.setTimeout(120_000);

async function staffPage(browser: Browser, username: string): Promise<Page> {
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
  return page;
}

/** Choose the option whose text contains `text`. */
async function choose(select: Locator, text: string) {
  await expect(
    select.locator("option", { hasText: text }).first(),
  ).toBeAttached();
  const value = await select
    .locator("option", { hasText: text })
    .first()
    .getAttribute("value");
  await select.selectOption(value ?? "");
}

const status = (page: Page) =>
  page.getByTestId("document-status").filter({ visible: true });

async function openCustomer(page: Page, name: string) {
  await page.goto("/erp/customers");
  await page.getByLabel("Search customers").fill(name);
  await page.getByRole("button", { name: "Search" }).click();
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
}

/** Fill the quotation or order form: customer, branch, warehouse and lines. */
async function fillDocument(
  page: Page,
  kind: "quotation" | "order",
  customer: string,
  lines: { sku: string; unit: string; quantity: string; discount?: string }[],
) {
  await page.getByLabel("Find customer").fill(customer);
  await choose(page.getByLabel("Customer", { exact: true }), customer);
  await choose(page.getByLabel("Branch"), "DOH");
  await choose(page.getByLabel("Supply from"), "WH-DOH");
  for (const line of lines) {
    await page.getByLabel("Item (barcode or SKU)").fill(line.sku);
    await page.getByRole("button", { name: "Find" }).click();
    await expect(page.getByText(line.sku).first()).toBeVisible();
    await page.locator(`#${kind}-unit`).selectOption({ label: line.unit });
    await page.locator(`#${kind}-qty`).fill(line.quantity);
    await page.locator(`#${kind}-discount`).fill(line.discount ?? "");
    await page.getByRole("button", { name: "Add line" }).click();
    await expect(
      page.getByRole("button", { name: `Remove ${line.sku}` }),
    ).toBeVisible();
  }
}

test("contractor: a discounted quotation is approved, converted and confirmed over credit with an override", async ({
  browser,
}) => {
  // The accountant tightens the contractor's credit so this order goes over it.
  const accountant = await staffPage(browser, "accountant");
  await openCustomer(accountant, "Al Noor Contracting");
  await accountant.getByLabel("New credit limit").fill("100");
  await accountant
    .getByLabel("Reason", { exact: true })
    .fill("E2E: tight limit for the test");
  await accountant.getByRole("button", { name: "Save credit" }).click();
  await expect(accountant.getByTestId("credit-credit-limit")).toHaveText(
    "100.00",
  );
  await expect(
    accountant.getByText("E2E: tight limit for the test"),
  ).toBeVisible();

  // The salesperson quotes 10 boxes of screws with a 5 % discount they may not give alone.
  const sales = await staffPage(browser, "doha.sales");
  await sales.goto("/erp/quotations");
  await sales.getByRole("button", { name: "New quotation" }).click();
  await fillDocument(sales, "quotation", "Al Noor Contracting", [
    { sku: "SCR-4X40", unit: "box", quantity: "10", discount: "5" },
  ]);
  await sales.getByLabel("Project").fill("Lusail villa");
  await sales.getByRole("button", { name: "Create quotation" }).click();
  await expect(status(sales)).toHaveText("Draft");
  await expect(
    sales.getByTestId("document-total").filter({ visible: true }),
  ).toHaveText("114.00 QAR");
  await sales.getByRole("button", { name: "Submit" }).click();
  await expect(status(sales)).toHaveText("Waiting for approval");
  await expect(sales.getByText("Needs approval").first()).toBeVisible();
  await expect(sales.getByRole("button", { name: "Approve" })).toHaveCount(0);
  const quotationUrl = sales.url();

  // The branch manager approves it.
  const manager = await staffPage(browser, "doha.manager");
  await manager.goto(quotationUrl);
  await manager.getByRole("button", { name: "Approve" }).click();
  await manager.getByLabel("Approval note").fill("Regular customer");
  await manager.getByRole("button", { name: "Approve" }).last().click();
  await expect(status(manager)).toHaveText("Approved");

  // The customer accepts; the salesperson converts it to an order with the same line.
  await sales.reload();
  await sales.getByRole("button", { name: "Customer accepted" }).click();
  await sales.getByLabel("Customer's order reference").fill("PO-7781");
  await sales.getByRole("button", { name: "Customer accepted" }).last().click();
  await expect(status(sales)).toHaveText("Accepted by the customer");
  await sales.getByRole("button", { name: "Convert to sales order" }).click();
  await expect(
    sales.getByRole("heading", { name: /^Sales order SO-/ }),
  ).toBeVisible();
  await expect(status(sales)).toHaveText("Draft");
  await expect(
    sales.getByTestId("document-total").filter({ visible: true }),
  ).toHaveText("114.00 QAR");
  await expect(
    sales.getByText("which needs a manager's override"),
  ).toBeVisible();

  // Confirming goes over the limit: refused for the salesperson.
  await sales.getByRole("button", { name: "Confirm order" }).click();
  await expect(
    sales.getByRole("heading", { name: "Over the credit limit" }),
  ).toBeVisible();
  await expect(
    sales.getByText("A branch manager can confirm it"),
  ).toBeVisible();
  await expect(sales.getByLabel("Reason to go over credit")).toHaveCount(0);
  const orderUrl = sales.url();

  // The manager confirms with a reason, then invoices the whole order.
  await manager.goto(orderUrl);
  await manager.getByRole("button", { name: "Confirm order" }).click();
  await manager
    .getByLabel("Reason to go over credit")
    .fill("Cheque received, clearing tomorrow");
  await manager.getByRole("button", { name: "Confirm with override" }).click();
  await expect(status(manager)).toHaveText("Confirmed");
  await expect(
    manager.getByText("Cheque received, clearing tomorrow"),
  ).toBeVisible();
  await manager.getByRole("button", { name: "Create invoice" }).click();
  await expect(status(manager)).toHaveText("Invoiced");
  const invoice =
    (
      await manager.getByRole("cell", { name: /^CI-/ }).first().textContent()
    )?.trim() ?? "";
  expect(invoice).toMatch(/^CI-/);

  // The invoice reaches the customer's statement once posted; the override is on record.
  await accountant.reload();
  await expect(
    accountant.getByText("Cheque received, clearing tomorrow"),
  ).toBeVisible();
  await accountant.getByRole("tab", { name: "Statement" }).click();
  await expect(async () => {
    await accountant.reload();
    await accountant.getByRole("tab", { name: "Statement" }).click();
    await expect(
      accountant.getByRole("cell", { name: invoice }).first(),
    ).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 30_000 });
  await accountant.getByRole("tab", { name: "History" }).click();
  await expect(accountant.getByRole("cell", { name: invoice })).toBeVisible();
});

test("wholesale: an order within credit is confirmed and invoiced in parts", async ({
  browser,
}) => {
  const sales = await staffPage(browser, "doha.sales");
  await sales.goto("/erp/sales-orders");
  await sales.getByRole("button", { name: "New sales order" }).click();
  await fillDocument(sales, "order", "Gulf Fixings Trading", [
    { sku: "CBL-2.5-RD", unit: "roll", quantity: "2" },
  ]);
  await sales.getByRole("button", { name: "Create order" }).click();
  await expect(status(sales)).toHaveText("Draft");
  // Wholesale prices: 2 rolls of 100 m at 2.40.
  await expect(
    sales.getByTestId("document-total").filter({ visible: true }),
  ).toHaveText("480.00 QAR");
  await sales.getByRole("button", { name: "Confirm order" }).click();
  await expect(status(sales)).toHaveText("Confirmed");
  // Salespeople take orders; invoicing is for staff who fulfil them.
  await expect(
    sales.getByRole("button", { name: "Create invoice" }),
  ).toHaveCount(0);

  const manager = await staffPage(browser, "doha.manager");
  await manager.goto(sales.url());
  await manager.getByLabel("Invoice quantity for CBL-2.5-RD").fill("1");
  await manager.getByRole("button", { name: "Create invoice" }).click();
  await expect(status(manager)).toHaveText("Partly invoiced");
  await expect(manager.getByText("240.00 of 480.00")).toBeVisible();
  await manager.getByRole("button", { name: "Create invoice" }).click();
  await expect(status(manager)).toHaveText("Invoiced");
});

test("retail: no credit, so an order on account is refused, and contacts are kept", async ({
  browser,
}) => {
  const sales = await staffPage(browser, "doha.sales");
  await openCustomer(sales, "Fatima Al-Kuwari");
  await sales.getByRole("tab", { name: "Contacts" }).click();
  await sales.getByLabel("Contact name").fill("Fatima Al-Kuwari");
  await sales.getByLabel("Contact phone").fill("+974 6600 4455");
  await sales.getByText("Primary contact").click();
  await sales.getByRole("button", { name: "Add contact" }).click();
  await expect(
    sales.getByRole("list", { name: "Contacts" }).getByText("Primary"),
  ).toBeVisible();
  await sales.getByRole("tab", { name: "Communications" }).click();
  await sales.getByLabel("Subject").fill("Asked about tile delivery");
  await sales.getByRole("button", { name: "Log it" }).click();
  await expect(
    sales
      .getByRole("list", { name: "Communication history" })
      .getByText("Asked about tile delivery"),
  ).toBeVisible();

  await sales.goto("/erp/sales-orders");
  await sales.getByRole("button", { name: "New sales order" }).click();
  await fillDocument(sales, "order", "Fatima Al-Kuwari", [
    { sku: "SCR-4X40", unit: "box", quantity: "1" },
  ]);
  await sales.getByRole("button", { name: "Create order" }).click();
  await expect(status(sales)).toHaveText("Draft");
  await sales.getByRole("button", { name: "Confirm order" }).click();
  await expect(
    sales.getByRole("heading", { name: "Over the credit limit" }),
  ).toBeVisible();
  await expect(status(sales)).toHaveText("Draft");
});

test("follow-ups: a quotation PDF, a credit note on an invoice and a till sale on account", async ({
  browser,
}) => {
  // The quotation list's first quotation prints as a PDF.
  const sales = await staffPage(browser, "doha.sales");
  await sales.goto("/erp/quotations");
  await sales.getByRole("link", { name: /^QT-/ }).first().click();
  const pdfLink = sales.getByRole("link", { name: "PDF" });
  const pdf = await sales.request.get(
    (await pdfLink.getAttribute("href")) ?? "",
  );
  expect(pdf.status()).toBe(200);
  expect(pdf.headers()["content-type"]).toBe("application/pdf");
  expect((await pdf.body()).subarray(0, 5).toString()).toBe("%PDF-");

  // The manager credits one roll of the wholesale order's first invoice, back to stock.
  const manager = await staffPage(browser, "doha.manager");
  await manager.goto("/erp/sales-orders");
  await manager
    .getByRole("row")
    .filter({ hasText: "Gulf Fixings" })
    .getByRole("link", { name: /^SO-/ })
    .first()
    .click();
  await manager.getByRole("link", { name: /^CI-/ }).first().click();
  await expect(
    manager.getByRole("heading", { name: /^Invoice CI-/ }),
  ).toBeVisible();
  await manager.getByLabel("Credit quantity for CBL-2.5-RD").fill("1");
  await manager.getByLabel("Reason").fill("Wrong colour returned");
  await manager.getByRole("button", { name: "Issue credit note" }).click();
  await expect(manager.getByTestId("credit-note-issued")).toContainText(
    /^CN-.* issued for 240\.00/,
  );
  await expect(
    manager.getByRole("cell", { name: "Wrong colour returned" }),
  ).toBeVisible();
  await expect(manager.getByText("Credited 240.00")).toBeVisible();
  // The roll waits in quarantine until someone with stock approval inspects it.
  await expect(
    manager.getByText(/returned: waiting for inspection/),
  ).toBeVisible();
  await manager.goto("/erp/sale-returns");
  await manager.getByRole("link", { name: /^CI-/ }).first().click();
  await manager.getByRole("button", { name: "Restock" }).click();
  await expect(manager.getByText(/returned: back in stock/)).toBeVisible();

  // At the till, the cashier charges a bag of cement to the wholesale customer's account.
  const cashier = await staffPage(browser, "doha.cashier");
  await cashier.goto("/pos");
  const open = cashier.getByRole("heading", { name: "Open a register" });
  await expect(
    open.or(cashier.getByRole("button", { name: "Close register" })),
  ).toBeVisible();
  if (await open.isVisible()) {
    await choose(cashier.getByLabel("Register", { exact: true }), "DOH-1");
    await cashier.getByLabel("Opening float (cash in the drawer)").fill("0.00");
    await cashier.getByRole("button", { name: "Open register" }).click();
  }
  await cashier.getByLabel("Find customer account").fill("Gulf Fixings");
  await cashier
    .getByRole("list", { name: "Customers" })
    .getByRole("button", { name: /Gulf Fixings Trading/ })
    .click();
  await expect(cashier.getByTestId("pos-customer")).toHaveText(
    "Gulf Fixings Trading",
  );
  const scan = cashier.getByLabel("Scan or type barcode, SKU or name");
  await scan.fill("CEM-OPC-50");
  await scan.press("Enter");
  await expect(
    cashier.getByRole("listitem", { name: "CEM-OPC-50" }),
  ).toBeVisible();
  await expect(
    cashier.getByRole("button", { name: "Pay", exact: true }),
  ).toBeEnabled();
  const total = await cashier.getByTestId("cart-total").innerText();
  await cashier.getByRole("button", { name: "Pay", exact: true }).click();
  const dialog = cashier.getByRole("dialog", { name: "Payment" });
  await dialog.getByRole("button", { name: "On account" }).click();
  await dialog.getByLabel("Amount").fill(total);
  await dialog.getByRole("button", { name: "Add payment" }).click();
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await expect(cashier.getByTestId("sale-number")).toHaveText(
    /^INV-DOH-\d{6}$/,
  );
  await cashier.getByRole("link", { name: "Print receipt" }).click();
  await expect(
    cashier.getByText(/Charged to Gulf Fixings Trading's account, due/),
  ).toBeVisible();
});
