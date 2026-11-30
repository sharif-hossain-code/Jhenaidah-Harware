import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against a running stack seeded with `seed_dev_data`.
 * See README ("End-to-end tests"). They are not part of the unit test run.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "off",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
