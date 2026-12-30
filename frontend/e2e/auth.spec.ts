import { expect, test } from "@playwright/test";
import { BUYER, signIn } from "./helpers";

test("sign in survives a reload, and sign out ends the session", async ({ page }) => {
  await signIn(page);

  // The access token lives in memory only: after a reload the session comes
  // back from the httpOnly refresh cookie.
  await page.reload();
  await expect(page.getByText(`Hi, ${BUYER.username}`)).toBeVisible();

  await page.getByRole("button", { name: "Logout" }).click();
  await expect(page.getByRole("link", { name: "Login" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("link", { name: "Login" })).toBeVisible();
  await expect(page.getByText(`Hi, ${BUYER.username}`)).toHaveCount(0);
});

test("a wrong password is refused", async ({ page }) => {
  await page.goto("/login");
  await page.getByPlaceholder("Username or email").fill(BUYER.username);
  await page.getByPlaceholder("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByRole("link", { name: "Login" })).toBeVisible();
  await expect(page.getByText(`Hi, ${BUYER.username}`)).toHaveCount(0);
});

test("signing in returns to the page that asked for it", async ({ page }) => {
  await signIn(page, "/orders");
  await expect(page).toHaveURL(/\/orders$/);
});
