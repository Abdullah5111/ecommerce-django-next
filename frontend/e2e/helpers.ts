import { expect, type Page } from "@playwright/test";

// Fixed demo account from `manage.py seed_demo`.
export const BUYER = { username: "buyer", password: "demo-buyer-123" };

/** Sign in through the login form and wait until the header greets the user. */
export async function signIn(page: Page, next?: string) {
  await page.goto(next ? `/login?next=${encodeURIComponent(next)}` : "/login");
  await page.getByPlaceholder("Username or email").fill(BUYER.username);
  await page.getByPlaceholder("Password").fill(BUYER.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(`Hi, ${BUYER.username}`)).toBeVisible();
}
