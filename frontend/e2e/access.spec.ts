import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test.skip(!PASSWORD, "Set E2E_PASSWORD to the password used with seed_dev_data.");

async function signIn(page: Page, username: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("wrong password shows an error and stays on the sign-in page", async ({ page }) => {
  await signIn(page, "owner", "definitely-wrong");
  await expect(page.locator("form [role=alert]")).toContainText("Incorrect username or password");
  await expect(page).toHaveURL(/\/login$/);
});

test("owner sees every branch and all administration screens", async ({ page }) => {
  await signIn(page, "owner");
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main" });
  for (const item of ["Branches", "Warehouses", "Users", "Roles", "Audit log"]) {
    await expect(nav.getByRole("link", { name: item })).toBeVisible();
  }
  await nav.getByRole("link", { name: "Branches" }).click();
  await expect(page.getByRole("cell", { name: "DOH", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "IND", exact: true })).toBeVisible();

  await nav.getByRole("link", { name: "Audit log" }).click();
  await expect(page.getByRole("cell", { name: "auth.login", exact: true }).first()).toBeVisible();
});

test("branch manager only sees their own branch, even when calling the API directly", async ({ page }) => {
  await signIn(page, "doha.manager");
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: "Users" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Roles" })).toHaveCount(0);

  await nav.getByRole("link", { name: "Branches" }).click();
  await expect(page.getByRole("cell", { name: "DOH", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "IND", exact: true })).toHaveCount(0);

  // Hiding screens is not the protection: the API itself refuses.
  const users = await page.request.get("/api/v1/users/");
  expect(users.status()).toBe(403);
  const roles = await page.request.get("/api/v1/roles/");
  expect(roles.status()).toBe(403);
});

test("signing out ends the session", async ({ page }) => {
  await signIn(page, "doha.cashier");
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  const me = await page.request.get("/api/v1/auth/me/");
  expect(me.status()).toBe(403);
});
