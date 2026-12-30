import { expect, test, type Page } from "@playwright/test";
import { signIn } from "./helpers";

// The backend runs with mock payments (PAYMENTS_MOCK, on with DEBUG), so
// placing an order confirms it immediately without Stripe Elements.

/** The input right after a form label (AddressForm labels aren't linked). */
const field = (page: Page, label: string) =>
  page.locator("label", { hasText: label }).locator("xpath=following-sibling::input[1]");

test("a signed-in buyer places an order and sees it as paid", async ({ page }) => {
  await signIn(page);

  await page.goto("/products/wireless-headphones");
  // The header count updates at once, but the server cart is saved by a
  // background request; wait for it, or the navigation below can cancel it.
  const saved = page.waitForResponse(
    (r) => r.url().includes("/api/cart/items/") && r.request().method() === "POST" && r.ok(),
  );
  await page.getByRole("button", { name: "Add to cart" }).first().click();
  await saved;
  await expect(page.getByRole("link", { name: /Cart/ }).first()).toContainText(/[1-9]/);

  await page.goto("/checkout");
  const saveAndUse = page.getByRole("button", { name: "Save & use this address" });
  const placeOrder = page.getByRole("button", { name: "Place order" });
  await expect(saveAndUse.or(placeOrder)).toBeVisible();

  if (await saveAndUse.isVisible()) {
    // First checkout for this account: add an address, which also places the order.
    await field(page, "Recipient *").fill("E2E Buyer");
    await field(page, "Address line 1 *").fill("742 Demo Street");
    await field(page, "City *").fill("Springfield");
    await field(page, "Postal code *").fill("62704");
    await saveAndUse.click();
  } else {
    await placeOrder.click();
  }

  await expect(page).toHaveURL(/\/orders\/\d+\?placed=1/);
  await expect(page.getByText("Thanks! Your order is confirmed.")).toBeVisible();
  await expect(page.getByText(/^paid$/i).first()).toBeVisible();

  // And it's listed under Orders.
  const orderId = page.url().match(/\/orders\/(\d+)/)![1];
  await page.goto("/orders");
  await expect(page.getByText(`#${orderId}`).first()).toBeVisible();
});
