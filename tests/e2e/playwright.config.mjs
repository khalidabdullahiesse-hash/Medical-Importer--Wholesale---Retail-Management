import { defineConfig } from "playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: /medical_accounting_dashboard\.spec\.mjs/,
  outputDir: "../../test-results/medical-accounting-dashboard/playwright-artifacts",
  timeout: 30_000,
  expect: { timeout: 5_000 },
  use: {
    baseURL: process.env.ODOO_BASE_URL || "http://127.0.0.1:8091",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
      : undefined,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  reporter: [
    ["line"],
    ["html", {
      open: "never",
      outputFolder: "../../test-results/medical-accounting-dashboard/playwright-report",
    }],
  ],
});
