import { defineConfig, devices } from "@playwright/test";

// End-to-end tests drive the real storefront against a real API: start the
// backend (seeded with `manage.py seed_demo`, mock payments) on :8000 and the
// built frontend on :3000 first (CI does both), then `npm run test:e2e`.
// E2E_BASE_URL points them somewhere else.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
