import { expect, test } from "@playwright/test";

// Catalog flows a guest can do: search, browse a category, open a product,
// add it to the cart. Product names come from backend/seed.py.

test("search finds a product and leaves out the rest", async ({ page }) => {
  await page.goto("/");
  const search = page.getByPlaceholder("Search products…").first();
  await search.fill("French Press");
  await search.press("Enter");

  await expect(page).toHaveURL(/search=French(\+|%20)Press/);
  await expect(page.getByRole("link", { name: /French Press/ }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: /Wireless Headphones/ })).toHaveCount(0);
});

test("a category page shows only its products", async ({ page }) => {
  await page.goto("/c/electronics/audio");
  await expect(page.getByRole("heading", { name: "Audio", level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: /Wireless Headphones/ }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: /Cotton T-Shirt/ })).toHaveCount(0);
});

test("a product page adds the item to the cart", async ({ page }) => {
  await page.goto("/products/wireless-headphones");
  await expect(page.getByRole("heading", { name: "Wireless Headphones", level: 1 })).toBeVisible();

  await page.getByRole("button", { name: "Add to cart" }).first().click();
  const cartLink = page.getByRole("link", { name: /Cart/ }).first();
  await expect(cartLink).toContainText("1");

  await cartLink.click();
  await expect(page).toHaveURL(/\/cart/);
  await expect(page.getByRole("heading", { name: "Your cart" })).toBeVisible();
  await expect(page.getByRole("main").getByText("Wireless Headphones", { exact: true })).toBeVisible();
});
