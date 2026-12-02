import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(
  !PASSWORD,
  "Set E2E_PASSWORD to the password used with seed_dev_data.",
);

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

test("the owner reads dashboards and exports; a branch manager sees only their reports", async ({
  page,
}) => {
  // The owner opens the sales dashboard; its figure is the report's total.
  await signIn(page, "owner");
  await page.goto("/erp/reports");
  await expect(page.getByRole("tab", { name: "Sales" })).toBeVisible();
  await expect(page.getByTestId("tile-net")).toBeVisible();
  const dashboard = await (
    await page.request.get("/api/v1/dashboards/sales/")
  ).json();
  const summary = await (
    await page.request.get("/api/v1/reports/sales-summary/")
  ).json();
  const net = dashboard.tiles.find((t: { key: string }) => t.key === "net");
  expect(net.value).toBe(summary.totals.net);

  await page.getByRole("link", { name: "Product profitability" }).click();
  await expect(
    page.getByRole("heading", { name: "Product profitability" }),
  ).toBeVisible();
  await expect(page.getByTestId("report-totals")).toBeVisible();
  for (const kind of ["csv", "xlsx", "pdf"]) {
    const href = await page
      .getByRole("link", { name: kind.toUpperCase(), exact: true })
      .getAttribute("href");
    const response = await page.request.get(href ?? "");
    expect(response.status()).toBe(200);
    expect(response.headers()["content-disposition"]).toContain(
      `product-profitability-`,
    );
  }
  await signOut(page);

  // The Doha manager sees branch reports but not profitability, and cannot export.
  await signIn(page, "doha.manager");
  await page.goto("/erp/reports");
  await expect(
    page.getByRole("link", { name: "Sales summary by day and channel" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Product profitability" }),
  ).toHaveCount(0);
  await page
    .getByRole("link", { name: "Sales summary by day and channel" })
    .click();
  await expect(page.getByTestId("report-totals")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "XLSX", exact: true }),
  ).toHaveCount(0);
  const refused = await page.request.get(
    "/api/v1/reports/sales-summary/?export=xlsx",
  );
  expect(refused.status()).toBe(403);
  const hidden = await page.request.get(
    "/api/v1/reports/product-profitability/",
  );
  expect(hidden.status()).toBe(403);
  await signOut(page);

  // A cashier has no reports at all.
  await signIn(page, "doha.cashier");
  const none = await page.request.get("/api/v1/reports/");
  expect(none.status()).toBe(403);
});
