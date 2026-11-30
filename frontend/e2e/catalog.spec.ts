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

test("owner creates a product, adds a pack unit and sees it priced per box", async ({ page }) => {
  const sku = `E2E-${Date.now()}`;
  await signIn(page, "owner");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Products" }).click();
  await page.getByRole("button", { name: "New product" }).click();
  await page.getByLabel("Name", { exact: true }).fill("E2E wall tile 30x60");
  await page.getByLabel("Base unit", { exact: true }).selectOption({ label: "m2 · Square metre" });
  await page.getByLabel("SKU").fill(sku);
  await page.getByLabel("Retail price per base unit (QAR)").fill("40");
  await page.getByRole("button", { name: "Create product" }).click();

  await expect(page.getByRole("heading", { name: "E2E wall tile 30x60" })).toBeVisible();
  await expect(page.getByRole("cell", { name: sku.toUpperCase() })).toBeVisible();

  await page.getByLabel("Unit", { exact: true }).selectOption({ label: "box · Box" });
  await page.getByLabel("m2 per unit").fill("1.08");
  await page.getByRole("button", { name: "Add unit" }).click();
  await expect(page.getByRole("cell", { name: "1 box = 1.08 m2" })).toBeVisible();

  await page.goto("/erp/price-check");
  await page.getByLabel("Item (barcode or SKU)").fill(sku);
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByText("E2E wall tile 30x60")).toBeVisible();
  await page.getByLabel("Quantity").fill("3");
  await page.getByLabel("Unit", { exact: true }).selectOption({ label: "box (1.08 m2)" });
  await page.getByRole("button", { name: "Get price" }).click();
  await expect(page.getByTestId("quote-unit-price")).toContainText("43.20 QAR"); // 40 x 1.08
  await expect(page.getByTestId("quote-line-total")).toContainText("129.60 QAR");
});

test("contractor gets the group quantity-break price; cashier cannot override", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/erp/price-check");
  await page.getByLabel("Item (barcode or SKU)").fill("6281000000011"); // cement bag barcode
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByText("Portland cement 50 kg")).toBeVisible();
  await page.getByLabel("Quantity").fill("600");
  await page.getByLabel("Search customers").fill("Al Noor");
  await page.getByLabel("Customer", { exact: true }).selectOption({ label: "C-0001 · Al Noor Contracting" });
  await page.getByRole("button", { name: "Get price" }).click();
  await expect(page.getByTestId("quote-unit-price")).toContainText("15.90 QAR");
  await expect(page.getByText("Customer group price list (CONTRACTORS)")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();

  await signIn(page, "doha.cashier");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: "Price lists" })).toHaveCount(0);
  await page.goto("/erp/price-check");
  await page.getByLabel("Item (barcode or SKU)").fill("CEM-OPC-50");
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByText("Portland cement 50 kg")).toBeVisible();
  await page.getByLabel("Branch").selectOption({ label: "DOH · Doha Showroom" });
  await page.getByLabel("Manual unit price (optional)").fill("10");
  await page.getByRole("button", { name: "Get price" }).click();
  await expect(page.getByText("You are not allowed to change prices here.")).toBeVisible();

  // Calling the API directly is refused the same way.
  const status = await page.evaluate(async () => {
    const r = await fetch("/api/v1/products/", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": document.cookie.match(/csrftoken=([^;]+)/)?.[1] ?? "" },
      body: JSON.stringify({ name: "x", base_unit: "00000000-0000-0000-0000-000000000000", variants: [{ sku: "X" }] }),
    });
    return r.status;
  });
  expect(status).toBe(403);
});

test("import checks a file before saving and reports row errors", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/erp/products/import");
  const csv = "sku,name,base_unit,retail_price\nE2E-IMP-1,Imported item,pc,5\n,Missing SKU,pc,abc\n";
  await page.getByLabel("File").setInputFiles({ name: "items.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByRole("button", { name: "Check file" }).click();
  await expect(page.getByText("problems, nothing saved")).toBeVisible();
  await expect(page.getByRole("cell", { name: "Enter a SKU without spaces (60 characters at most)." })).toBeVisible();
  await expect(page.getByRole("button", { name: /Import \d+ rows/ })).toHaveCount(0);
});
