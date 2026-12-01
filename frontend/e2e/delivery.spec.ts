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

async function buyForDelivery(page: Page): Promise<{ number: string; url: string }> {
  await page.goto("/en");
  const box = page.getByRole("searchbox");
  await box.fill("cement");
  await box.press("Enter");
  await expect(page).toHaveURL(/\/search\?q=/);
  await page.getByRole("link", { name: /Portland cement 50 kg/ }).filter({ visible: true }).first().click();
  await page.getByLabel("Quantity", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Add to cart" }).click();
  await expect(page.getByText("Added to your cart.")).toBeVisible();
  await page.goto("/en/checkout");
  await page.getByRole("radio", { name: /^Delivery/ }).check();
  // The store has delivery zones: the first (Doha city) is chosen.
  await expect(page.getByLabel("Delivery zone")).toHaveValue(/.+/);
  await choose(page.getByLabel("Delivery zone"), "Al Rayyan");
  await expect(page.getByTestId("checkout-total")).toHaveText(/QAR/);
  await page.getByLabel("Full name").fill("Site Buyer");
  await page.getByLabel("Mobile number").fill("+974 5555 0303");
  await page.getByLabel("Email").fill(`site.${Date.now()}@example.com`);
  await page.getByLabel("Area").fill("Muaither");
  await page.getByLabel("Street").fill("Street 12");
  await page.getByLabel("Building or villa").fill("Villa 4");
  await page.getByRole("button", { name: "Place order and pay" }).click();
  await expect(page).toHaveURL(/\/sandbox-pay\//);
  await page.getByRole("button", { name: "Pay (test)" }).click();
  await expect(page).toHaveURL(/\/en\/orders\/WEB-\d{6}\?key=/);
  return { number: (await page.getByTestId("order-number").innerText()).trim(), url: page.url() };
}

test("gate: an online order is picked, dispatched and delivered with proof", async ({ page, browser }) => {
  const order = await buyForDelivery(page);
  await expect(page.getByText("QAR 40.00")).toBeVisible(); // the Al Rayyan zone fee

  // The central warehouse picks it.
  const store = await staffPage(browser, "central.store");
  await store.goto("/erp/deliveries");
  const toPick = store.getByRole("listitem").filter({ hasText: order.number });
  await toPick.getByRole("button", { name: "Create pick list" }).click();
  await expect(store.getByRole("heading", { name: /^Pick list PICK-/ })).toBeVisible();
  await expect(store.getByText("CEM-OPC-50")).toBeVisible();
  await store.getByRole("button", { name: "Confirm picked" }).click();
  await expect(store.getByTestId("document-status")).toHaveText("Picked");

  // Plan the delivery, then schedule it on a driver and vehicle.
  await store.goto("/erp/deliveries");
  await store.getByRole("listitem").filter({ hasText: order.number }).getByRole("button", { name: "Plan delivery" }).click();
  await expect(store.getByRole("heading", { name: /^Delivery DLV-/ })).toBeVisible();
  const deliveryNumber = (await store.getByRole("heading", { name: /^Delivery DLV-/ }).innerText()).replace("Delivery ", "").trim();
  const deliveryId = store.url().split("/").pop();
  await store.getByRole("button", { name: "Schedule and assign" }).click();
  await store.getByLabel("Time slot").selectOption("afternoon");
  await choose(store.getByLabel("Driver"), "Rashid Khan");
  await choose(store.getByLabel("Vehicle"), "123456");
  await store.getByRole("button", { name: "Save schedule" }).click();
  await expect(store.getByTestId("document-status")).toHaveText("Scheduled");

  // The customer sees the plan.
  await page.goto(order.url);
  await expect(page.getByTestId("order-deliveries")).toContainText("Scheduled");

  // The driver takes it out and confirms it with a signature.
  const driver = await staffPage(browser, "driver1");
  await driver.goto("/erp/my-deliveries");
  await driver.getByRole("link", { name: new RegExp(deliveryNumber) }).click();
  await expect(driver.getByRole("heading", { name: `Delivery ${deliveryNumber}` })).toBeVisible();
  await driver.getByRole("button", { name: "Dispatch (out for delivery)" }).click();
  await expect(driver.getByTestId("document-status")).toHaveText("Out for delivery");
  await driver.getByRole("button", { name: "Confirm delivery" }).click();
  await driver.getByLabel("Received by").fill("Site foreman");
  const pad = driver.getByTestId("signature-pad");
  const box = (await pad.boundingBox())!;
  await driver.mouse.move(box.x + 20, box.y + box.height / 2);
  await driver.mouse.down();
  for (let i = 1; i <= 10; i++) await driver.mouse.move(box.x + 20 + i * 25, box.y + box.height / 2 + (i % 2 ? 15 : -15));
  await driver.mouse.up();
  await expect(driver.getByText("Signed.")).toBeVisible();
  await driver.getByRole("button", { name: "Confirm delivery" }).click();
  await expect(driver.getByTestId("document-status")).toHaveText("Delivered");
  await expect(driver.getByTestId("proof")).toContainText("Site foreman");
  await expect(driver.getByRole("img", { name: "Recipient signature" })).toBeVisible();
  // The image is streamed only after a permission check, never cached.
  const proofPath = `/api/v1/deliveries/${deliveryId}/proof/signature/`;
  const proof = await driver.request.get(proofPath);
  expect(proof.status()).toBe(200);
  expect(proof.headers()["cache-control"]).toBe("private, no-store");
  const anonymous = await (await browser.newContext()).request.get(proofPath);
  expect([401, 403]).toContain(anonymous.status());

  // The customer sees it delivered; payment status is unchanged.
  await page.goto(order.url);
  const status = page.getByTestId("order-status");
  await expect(status.getByText("Completed")).toBeVisible();
  await expect(status.getByText("Paid")).toBeVisible();
  await expect(status.getByText("Delivered")).toBeVisible();
  await expect(page.getByTestId("order-deliveries")).toContainText("Received by Site foreman");
});
