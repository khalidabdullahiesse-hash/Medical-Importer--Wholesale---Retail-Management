import { expect, test } from "playwright/test";

const actionId = process.env.ODOO_DASHBOARD_ACTION_ID || "549";
const dashboardPath = `/odoo/action-${actionId}`;

async function login(page, login, password, redirect = dashboardPath) {
  await page.goto(`/web/login?redirect=${encodeURIComponent(redirect)}`);
  const chooser = page.getByRole("button", { name: new RegExp(`^${login}\\b`) });
  if (await chooser.count()) {
    await chooser.click();
  }
  const email = page.getByRole("textbox", { name: /Email/ });
  if (await email.count()) {
    await email.fill(login);
  }
  await page.getByRole("textbox", { name: "Password" }).fill(password);
  await page.getByRole("button", { name: "Log in", exact: true }).click();
}

test.describe("medical accounting dashboard", () => {
  test.beforeEach(async ({ page }) => {
    await login(
      page,
      process.env.ODOO_ADMIN_LOGIN || "admin",
      process.env.ODOO_ADMIN_PASSWORD || "admin",
    );
    await expect(page.getByTestId("finance-dashboard")).toBeVisible();
  });

  test("reconciles seeded KPIs and risk totals", async ({ page }) => {
    await expect(page.getByTestId("kpi-sales")).toContainText("3,300.00 Br");
    await expect(page.getByTestId("kpi-gross-profit")).toContainText("1,500.00 Br");
    await expect(page.getByTestId("kpi-net-profit")).toContainText("-2,200.00 Br");
    await expect(page.getByTestId("kpi-cash")).toContainText("5,200.00 Br");
    await expect(page.getByTestId("kpi-bank")).toContainText("9,200.00 Br");
    await expect(page.getByTestId("kpi-receivables")).toContainText("2,600.00 Br");
    await expect(page.getByTestId("kpi-payables")).toContainText("2,400.00 Br");
    await expect(page.getByTestId("kpi-inventory")).toContainText("9,500.00 Br");
    await expect(page.getByText("Estimated costs").locator("..")).toContainText("2,550.00 Br");
    await expect(page.getByText("Actual landed costs").locator("..")).toContainText("2,550.00 Br");
    await expect(page.getByText("Cash + bank now").locator("..")).toContainText("14,400.00 Br");
    await expect(page.getByText("Projected 30-day liquidity").locator("..")).toContainText("15,500.00 Br");
  });

  test("keeps dynamic filter selections after refresh", async ({ page }) => {
    await page.getByTestId("currency-filter").selectOption({ label: "USD" });
    await expect(page.getByTestId("currency-filter")).toHaveValue("1");
    await expect(page.getByTestId("kpi-sales")).toContainText("$");

    await page.getByTestId("warehouse-filter").selectOption({ label: "My Company" });
    await expect(page.getByTestId("warehouse-filter")).toHaveValue("1");
  });

  test("renders an empty custom period without stale P&L", async ({ page }) => {
    await page.getByTestId("period-filter").selectOption("custom");
    await page.getByRole("textbox", { name: "From" }).fill("2025-01-01");
    await page.getByRole("textbox", { name: "To" }).fill("2025-01-31");
    await page.getByRole("textbox", { name: "To" }).press("Tab");
    await expect(page.getByTestId("kpi-sales")).toContainText("0.00 Br");
    await expect(page.getByText("No posted profit-and-loss entries in this period.")).toBeVisible();
  });

  test("opens overdue invoice and expired-lot queues", async ({ page }) => {
    await page.getByRole("button", { name: /Customer invoices overdue.*1/ }).click();
    await expect(page.getByText("MED-TEST Customer Pharmacy")).toBeVisible();
    await page.getByRole("link", { name: "Finance Dashboard" }).click();
    await page.getByRole("button", { name: /Expired stock still available.*1/ }).click();
    await expect(page.getByText("MED-TEST-AB-EXPIRED")).toBeVisible();
  });

  test("is usable at the mobile breakpoint", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByRole("heading", { name: "Finance & Medical Stock" })).toBeVisible();
    await expect(page.getByTestId("period-filter")).toBeVisible();
    await expect(page.getByTestId("kpi-sales")).toBeVisible();
  });
});

test("non-finance user cannot call the dashboard directly", async ({ page }) => {
  await login(
    page,
    process.env.ODOO_SALES_LOGIN || "med-test-sales",
    process.env.ODOO_SALES_PASSWORD || "sales-test",
  );
  await page.goto(dashboardPath);
  await expect(page.getByRole("heading", { name: "Access Error" })).toBeVisible();
  await expect(page.getByText("You are not allowed to view the finance dashboard.")).toBeVisible();
});
