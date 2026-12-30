import { expect, test } from "@playwright/test";

test("home page lists seeded products", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/Shop/);
  // A product from the seed catalog, rendered by the server from the API.
  await expect(page.getByRole("link", { name: /Wireless Headphones/ }).first()).toBeVisible();
  await expect(page.getByText("Backend unreachable")).toHaveCount(0);
});
