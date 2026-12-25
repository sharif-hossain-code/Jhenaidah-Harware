import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(!PASSWORD, "Set E2E_PASSWORD to the password used with seed_dev_data.");

async function signIn(page: Page, username: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
}

async function signOut(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/login/);
}

async function findItem(page: Page, code: string, name: string) {
  await page.getByLabel("Item (barcode or SKU)").fill(code);
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByText(name).first()).toBeVisible();
}

test("gate: purchase order → goods receipt → stock balance", async ({ page }) => {
  await signIn(page, "buyer");
  await page.goto("/erp/purchase-orders");
  await page.getByRole("button", { name: "New purchase order" }).click();
  await page.getByLabel("Supplier", { exact: true }).selectOption({ label: "QNC · Qatar National Cement Co." });
  await page.getByLabel("Deliver to").selectOption({ label: "WH-CEN · Central Warehouse" });
  await findItem(page, "CEM-OPC-50", "Portland cement 50 kg");
  await page.getByLabel("Quantity").fill("50");
  await page.getByLabel("Unit price").fill("14.20");
  await page.getByRole("button", { name: "Add line" }).click();
  await page.getByRole("button", { name: "Submit order" }).click();

  await expect(page.getByRole("heading", { name: /Purchase order PO-/ })).toBeVisible();
  const heading = await page.getByRole("heading", { name: /Purchase order PO-/ }).innerText();
  const number = heading.replace("Purchase order ", "");
  await expect(page.getByText("Within the approval limit", { exact: true })).toBeVisible();
  await expect(page.getByTestId("po-total")).toHaveText("710.00 QAR");
  // Buyers order but do not receive.
  await expect(page.getByRole("heading", { name: "Receive a delivery" })).toHaveCount(0);
  const url = page.url();
  await signOut(page);

  await signIn(page, "central.store");
  await page.goto(url);
  await page.getByLabel("Accepted quantity for CEM-OPC-50").fill("30");
  await page.getByLabel("Rejected quantity for CEM-OPC-50").fill("2");
  await page.getByLabel("Rejection reason for CEM-OPC-50").fill("Torn bags");
  await page.getByRole("button", { name: "Record receipt" }).click();
  await expect(page.getByTestId("document-status")).toHaveText("Partially received");
  const grn = page.getByText(/GRN-\d{6}/).first();
  await expect(grn).toBeVisible();
  const grnNumber = (await grn.innerText()).match(/GRN-\d{6}/)![0];
  expect(number).toMatch(/^PO-\d{6}$/);

  // The receipt is one movement in the ledger, referencing the goods receipt.
  await page.goto("/erp/stock/movements");
  await page.getByLabel("Search").fill(grnNumber);
  const row = page.getByRole("row", { name: /Purchase receipt/ });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("+30 bag");
  await expect(row).toContainText(grnNumber);
});

test("transfer with a partial receipt at the other warehouse", async ({ page }) => {
  await signIn(page, "doha.manager");
  await page.goto("/erp/transfers");
  await page.getByRole("button", { name: "New transfer" }).click();
  await page.getByLabel("From warehouse").selectOption({ label: "WH-DOH · Doha Store Room" });
  await page.getByLabel("To warehouse").selectOption({ label: "WH-CEN · Central Warehouse" });
  await findItem(page, "SCR-4X40", "Wood screw 4x40");
  await page.getByLabel("From location").selectOption({ index: 1 });
  await page.getByLabel(/^Quantity/).fill("10");
  await page.getByRole("button", { name: "Add line" }).click();
  await page.getByRole("button", { name: "Create transfer" }).click();
  await expect(page.getByRole("heading", { name: /Transfer TRF-/ })).toBeVisible();
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("button", { name: "Dispatch" }).click();
  await expect(page.getByTestId("document-status")).toHaveText("Dispatched");
  const url = page.url();
  await signOut(page);

  await signIn(page, "central.store");
  await page.goto(url);
  await page.getByLabel("Received quantity for SCR-4X40").fill("4");
  await page.getByRole("button", { name: "Receive", exact: true }).click();
  await expect(page.getByTestId("document-status")).toHaveText("Partially received");
  await expect(page.getByRole("cell", { name: "6", exact: true })).toBeVisible(); // still in transit
});

test("an adjustment waits for someone else to approve it", async ({ page }) => {
  await signIn(page, "central.store");
  await page.goto("/erp/adjustments");
  await page.getByRole("button", { name: "New adjustment" }).click();
  await page.getByLabel("Warehouse").first().selectOption({ label: "WH-CEN · Central Warehouse" });
  await page.getByLabel("Reason").selectOption({ label: "Found stock" });
  await findItem(page, "PIPE-PVC-110", "PVC pipe 110 mm");
  await page.getByLabel(/^Quantity/).fill("6");
  await page.getByRole("button", { name: "Add line" }).click();
  await page.getByRole("button", { name: "Submit for approval" }).click();
  await expect(page.getByTestId("document-status")).toHaveText("Waiting for approval");
  await expect(page.getByRole("button", { name: "Approve and post" })).toHaveCount(0);
  const url = page.url();
  await signOut(page);

  await signIn(page, "stock.manager");
  await page.goto(url);
  await page.getByRole("button", { name: "Approve and post" }).click();
  await expect(page.getByTestId("document-status")).toHaveText("Approved and posted");
});

test("low-stock report lists items under their minimum; cashiers cannot change stock", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/erp/stock");
  await page.getByLabel("Low stock only").click();
  await expect(page.getByLabel("Low stock only")).toBeChecked();
  const row = page.getByRole("row", { name: /WH-DOH.*CEM-OPC-50.*Low · order/ });
  await expect(row).toBeVisible();
  await expect(row).toContainText("Low · order");
  await signOut(page);

  await signIn(page, "doha.cashier");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: "Stock", exact: true })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Purchase orders" })).toHaveCount(0);
  await page.goto("/erp/transfers");
  await expect(page.getByRole("button", { name: "New transfer" })).toHaveCount(0);
  const status = await page.evaluate(async () => {
    const r = await fetch("/api/v1/stock-adjustments/", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": document.cookie.match(/csrftoken=([^;]+)/)?.[1] ?? "" },
      body: JSON.stringify({ warehouse: "00000000-0000-0000-0000-000000000000", reason: "found", lines: [] }),
    });
    return r.status;
  });
  expect(status).toBe(403);
});
