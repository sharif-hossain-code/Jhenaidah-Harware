import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(
  !PASSWORD,
  "Set E2E_PASSWORD to the password used with seed_dev_data.",
);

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

test("a sale covered by a warranty is claimed, inspected, repaired and completed", async ({
  page,
}) => {
  // The owner sets a 12-month policy on cement from today.
  const code = `E2E-${Date.now().toString(36).toUpperCase()}`;
  await signIn(page, "owner");
  await page.goto("/erp/warranty/policies");
  await page.getByLabel("Code").fill(code);
  await page.getByLabel("Name").fill("Twelve months");
  await page.getByLabel("Months").fill("12");
  await page.getByLabel("Terms").fill("Manufacturing faults only.");
  await page.getByRole("button", { name: "Create policy" }).click();
  const policy = page.getByLabel("Policy", { exact: true });
  await expect(policy.locator("option", { hasText: code })).toHaveCount(1);
  await policy.selectOption({ label: `${code} · Twelve months` });
  await page.getByLabel("Covers").selectOption("product");
  await page.getByLabel("Find product").fill("Portland");
  const product = page.getByLabel("Product", { exact: true });
  await expect(
    product.locator("option", { hasText: "Portland cement 50 kg" }),
  ).toHaveCount(1);
  await product.selectOption({ label: "Portland cement 50 kg" });
  await page.getByRole("button", { name: "Apply from today" }).click();
  await expect(
    page
      .getByRole("row")
      .filter({ hasText: "Product: Portland cement 50 kg" })
      .filter({ hasText: code }),
  ).toContainText("Now");
  await signOut(page);

  // The cashier sells a bag, then takes the claim in at the counter.
  await signIn(page, "doha.cashier");
  await page.goto("/pos");
  const closeButton = page.getByRole("button", { name: "Close register" });
  await expect(
    page.getByRole("heading", { name: "Open a register" }).or(closeButton),
  ).toBeVisible();
  if (await closeButton.isVisible()) {
    await closeButton.click();
    await page.getByLabel("Counted cash").fill("0.00");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Close register" })
      .click();
    await expect(page.getByTestId("expected-cash")).toBeVisible();
    await page.goto("/pos");
  }
  const register = page.getByLabel("Register", { exact: true });
  const doh2 = await register
    .locator("option", { hasText: "DOH-2" })
    .getAttribute("value");
  await register.selectOption(doh2!);
  await page.getByLabel("Opening float (cash in the drawer)").fill("100.00");
  await page.getByRole("button", { name: "Open register" }).click();
  const scan = page.getByLabel("Scan or type barcode, SKU or name");
  await scan.fill(CEMENT_BARCODE);
  await scan.press("Enter");
  await expect(
    page.getByRole("listitem", { name: "CEM-OPC-50" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Pay", exact: true }).click();
  const pay = page.getByRole("dialog", { name: "Payment" });
  await pay.getByRole("button", { name: "Add payment" }).click();
  await pay.getByRole("button", { name: "Complete sale" }).click();
  await expect(page.getByTestId("sale-number")).toHaveText(/^INV-DOH-\d{6}$/);
  const invoice = await page.getByTestId("sale-number").innerText();
  await page.getByRole("button", { name: "New sale" }).click();
  await page.getByRole("button", { name: "Close register" }).click();
  await page.getByLabel("Counted cash").fill("0.00");
  await page
    .getByRole("dialog", { name: "Close register" })
    .getByRole("button", { name: "Close register" })
    .click();
  await expect(page.getByTestId("expected-cash")).toBeVisible();

  await page.goto("/erp/warranty");
  await page
    .getByLabel("Receipt, online order or invoice number")
    .fill(invoice);
  await page.getByRole("button", { name: "Find sale" }).click();
  await expect(
    page.getByRole("cell", {
      name: /^Covered until \d{4}-\d{2}-\d{2} Twelve months$/,
    }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Claim CEM-OPC-50" }).click();
  await page.getByLabel("Problem").fill("Bag hardened inside");
  await page.getByRole("button", { name: "Take in claim" }).click();
  await expect(
    page.getByRole("heading", { name: /^Warranty claim WAR-\d{6}$/ }),
  ).toBeVisible();
  await expect(page.getByTestId("claim-status")).toHaveText(
    "Received, waiting for inspection",
  );
  const claimUrl = page.url();
  // A cashier cannot decide.
  await expect(
    page.getByRole("button", { name: "Approve repair" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Record inspection" }).click();
  await page
    .getByLabel("What did the inspection find?")
    .fill("Moisture in the batch");
  await page.getByRole("button", { name: "Record inspection" }).last().click();
  await expect(page.getByTestId("claim-status")).toHaveText(
    "Inspected, waiting for a decision",
  );
  await signOut(page);

  // The manager approves a repair and completes it; the history shows every step.
  await signIn(page, "doha.manager");
  await page.goto(claimUrl);
  await page.getByRole("button", { name: "Approve repair" }).click();
  await page.getByRole("button", { name: "Approve repair" }).last().click();
  await expect(page.getByTestId("claim-status")).toHaveText("Approved: repair");
  await page.getByRole("button", { name: "Complete" }).click();
  await page.getByLabel("Note (optional)").fill("Exchanged at the counter");
  await page.getByRole("button", { name: "Complete" }).last().click();
  await expect(page.getByTestId("claim-status")).toHaveText("Completed");
  await expect(
    page.getByRole("list", { name: "Service history" }).getByRole("listitem"),
  ).toHaveCount(4);
});
