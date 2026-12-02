import { expect, test, type Browser, type Locator, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(!PASSWORD, "Set E2E_PASSWORD to the password used with seed_dev_data.");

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
  const value = await select.locator("option", { hasText: text }).first().getAttribute("value");
  await select.selectOption(value ?? "");
}

test("an accountant posts and reverses a journal, and the books reconcile", async ({ browser }) => {
  const page = await staffPage(browser, "accountant");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Accounting" }).click();
  await expect(page.getByRole("heading", { name: "Accounting" })).toBeVisible();
  // The sample data was posted automatically: nothing is waiting or failed.
  await expect(page.getByTestId("events-failed")).toHaveText("0");
  await expect(page.getByTestId("events-pending")).toHaveText("0");

  // A manual journal: rent paid from the bank.
  await page.goto("/erp/accounting/journals/new");
  await page.getByLabel("Memo").fill("E2E rent for the month");
  await choose(page.getByLabel("Account, line 1"), "6100");
  await page.getByLabel("Debit, line 1").fill("1500");
  await choose(page.getByLabel("Account, line 2"), "1030");
  await page.getByLabel("Credit, line 2").fill("1499.99");
  await expect(page.getByTestId("draft-totals")).toContainText("Difference 0.01");
  await page.getByLabel("Credit, line 2").fill("1500");
  await expect(page.getByTestId("draft-totals")).toContainText("Balanced");
  // Control accounts (inventory, receivables, payables) are not offered.
  await expect(page.getByLabel("Account, line 1").locator("option", { hasText: "1200" })).toHaveCount(0);
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByTestId("document-status").filter({ visible: true })).toHaveText("draft");

  await page.getByRole("button", { name: "Post", exact: true }).click();
  await expect(page.getByTestId("document-status").filter({ visible: true })).toHaveText("posted");
  const number = (await page.getByRole("heading", { level: 1 }).textContent())?.trim() ?? "";
  expect(number).toMatch(/^JV-/);
  // A posted journal has no edit or delete; it can only be reversed.
  await expect(page.getByRole("button", { name: "Edit" })).toHaveCount(0);

  await page.getByRole("button", { name: "Reverse" }).click();
  await page.getByLabel("Reason").fill("Entered twice");
  await page.getByRole("button", { name: "Post reversal" }).click();
  await expect(page.getByText(`Reverses ${number}`)).toBeVisible();
  await page.getByRole("link", { name: `Reverses ${number}` }).click();
  await expect(page.getByRole("link", { name: /Reversed by JV-/ }).first()).toBeVisible();
  // Once reversed it cannot be reversed again.
  await expect(page.getByRole("button", { name: "Reverse" })).toHaveCount(0);
  await expect(page.getByTestId("document-status").filter({ visible: true })).toHaveText("posted");

  // Reports read from the ledger: the trial balance and balance sheet balance, and
  // the ledger agrees with the stock ledger and with the operations behind it.
  await page.goto("/erp/accounting/reports");
  await expect(page.getByTestId("report-check").filter({ visible: true })).toHaveText("Balanced");
  await page.getByRole("tab", { name: "Balance sheet" }).click();
  await expect(page.getByTestId("report-check").filter({ visible: true })).toHaveText("Balanced");
  await page.getByRole("tab", { name: "Reconciliation" }).click();
  await expect(page.getByTestId("inventory-check")).toContainText("Reconciled");
  await expect(page.getByTestId("source-check")).toContainText("Reconciled");
  await expect(page.getByRole("cell", { name: "Delivery charges" })).toBeVisible();

  // The general ledger for rent shows both the journal and its reversal.
  await page.getByRole("tab", { name: "General ledger" }).click();
  await choose(page.getByLabel("Account", { exact: true }), "6100");
  await expect(page.getByRole("link", { name: number, exact: true })).toBeVisible();
});

test("a cashier cannot see or open accounting", async ({ browser }) => {
  const page = await staffPage(browser, "doha.cashier");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Accounting" })).toHaveCount(0);
  // Hiding the link is not the control: the API refuses too.
  const response = await page.request.get("/api/v1/accounting/reports/trial-balance/");
  expect(response.status()).toBe(403);
});
