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

function qatarDate(offsetDays = 0): string {
  const d = new Date(Date.now() + offsetDays * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Qatar" }).format(d);
}

test("HR adds an employee, the branch records attendance and leave, payroll stays a record", async ({
  page,
}) => {
  const name = `Test Hire ${Date.now().toString(36)}`;

  // HR adds an employee at Doha with personal details.
  await signIn(page, "hr.manager");
  await page.goto("/erp/employees");
  await page.getByLabel("Full name").fill(name);
  await page.getByLabel("Job title").fill("Yard helper");
  const works = page.getByLabel("Works at");
  await works.selectOption({
    label: (
      await works.locator("option", { hasText: "DOH" }).innerText()
    ).trim(),
  });
  await page.getByLabel("Hire date").fill(qatarDate(-40));
  await page.getByLabel("ID number").fill("28400012345");
  await page.getByRole("button", { name: "Add employee" }).click();
  await expect(
    page.getByRole("heading", { name: new RegExp(`^EMP-\\d{4} ${name}$`) }),
  ).toBeVisible();
  const number = (
    await page.getByRole("heading", { name: new RegExp(name) }).innerText()
  ).split(" ")[0];
  await expect(page.getByText("28400012345")).toBeVisible();
  const employeeUrl = page.url();
  // HR does not see pay or payroll.
  await expect(page.getByText("Pay terms")).toHaveCount(0);
  await signOut(page);

  // The Doha manager records today's attendance and asks for two days of unpaid leave.
  await signIn(page, "doha.manager");
  await page.goto(employeeUrl);
  await expect(
    page.getByRole("heading", { name: new RegExp(name) }),
  ).toBeVisible();
  await expect(page.getByText("28400012345")).toHaveCount(0);
  await page.goto("/erp/attendance");
  const branch = page.getByLabel("Branch");
  await branch.selectOption({
    label: (
      await branch.locator("option", { hasText: "DOH" }).innerText()
    ).trim(),
  });
  await page.getByRole("button", { name: `Record ${number}` }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId(`attendance-${number}`)).toHaveText("Present");
  await page.getByRole("button", { name: `Correct ${number}` }).click();
  await page.getByLabel("Why the correction").fill("Arrived late");
  await page.getByLabel("In", { exact: true }).fill("09:15");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toContainText(
    "09:15",
  );

  await page.goto("/erp/leave");
  const employee = page.getByLabel("Employee");
  await expect(employee.locator("option", { hasText: name })).toHaveCount(1);
  await employee.selectOption({ label: `${number} · ${name}` });
  await page
    .getByLabel("Type")
    .selectOption({ label: "Unpaid leave (unpaid)" });
  await page.getByLabel("From", { exact: true }).fill(qatarDate(30));
  await page.getByLabel("To", { exact: true }).fill(qatarDate(31));
  await page.getByLabel("Reason").fill("Family visit");
  await page.getByRole("button", { name: "Ask for leave" }).click();
  const row = page.getByRole("row", { name: new RegExp(name) });
  await expect(row).toContainText("Waiting for approval");
  // Branch managers cannot approve leave.
  await expect(row.getByRole("button", { name: /^Approve/ })).toHaveCount(0);
  // Nor see payroll.
  await page.goto("/erp/payroll");
  await expect(page.getByRole("alert").first()).toContainText(/permission/i);
  await signOut(page);

  // HR approves the leave.
  await signIn(page, "hr.manager");
  await page.goto("/erp/leave");
  const waiting = page.getByRole("row", { name: new RegExp(name) });
  await waiting.getByRole("button", { name: /^Approve LV-/ }).click();
  await waiting.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toHaveCount(
    0,
  );
  await signOut(page);

  // The accountant works out this month: a record, clearly not statutory payroll.
  await signIn(page, "accountant");
  await page.goto("/erp/payroll");
  await expect(
    page.locator("[data-testid=payroll-notice]:visible"),
  ).toContainText("not statutory payroll");
  const thisMonth = new Intl.DateTimeFormat("en-GB", {
    month: "long",
    year: "numeric",
    timeZone: "Asia/Qatar",
  }).format(new Date());
  const existing = page.getByRole("link", { name: thisMonth });
  await expect(
    existing.or(page.getByText("No payroll records yet.")),
  ).toBeVisible();
  if (await existing.count()) {
    await existing.click();
  } else {
    await page.getByRole("button", { name: "Calculate" }).click();
  }
  await expect(
    page.getByRole("heading", { name: `Payroll record, ${thisMonth}` }),
  ).toBeVisible();
  await expect(
    page.locator("[data-testid=payroll-notice]:visible"),
  ).toContainText("not a WPS salary file");
  await expect(page.getByRole("row", { name: /Doha Cashier/ })).toBeVisible();
  // A month approved in an earlier run was worked out before this employee existed.
  if ((await page.getByTestId("run-status").innerText()).includes("Draft")) {
    await page.getByRole("button", { name: "Calculate again" }).click();
    await expect(
      page.getByText(new RegExp(`${number} ${name} \\(no pay terms\\)`)),
    ).toBeVisible();
  }
  // The accountant calculated it, so cannot approve it.
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
});
