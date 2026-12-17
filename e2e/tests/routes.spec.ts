import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test.describe("discovery-driven result routes", () => {
  test("redirects a legacy role path to the first enabled route", async ({ page }) => {
    await page.goto("/results/clinician");
    await signIn(page);

    await expect(page).toHaveURL(/\/results\/treatment-resistance-demo/);
    await expect(page.getByRole("button", { name: "Calculate" })).toBeVisible();
  });

  test("shows a not-found message with a link back to the first route", async ({ page }) => {
    await page.goto("/results/unknown-route");
    await signIn(page);

    await expect(page.getByText(/was not found/)).toBeVisible();
    await page.getByRole("link", { name: "Go to Treatment resistance (demo)" }).click();

    await expect(page).toHaveURL(/\/results\/treatment-resistance-demo/);
    await expect(page.getByRole("button", { name: "Calculate" })).toBeVisible();
  });
});
