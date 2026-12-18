import { expect, test, type Page } from "@playwright/test";
import { signIn } from "./helpers";

async function openPatientProfile(page: Page, name: string): Promise<string> {
  await page.goto("/");
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Patients" })).toBeVisible();
  await page
    .getByRole("row", { name: new RegExp(name) })
    .getByRole("button", { name: "Open profile" })
    .click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
  return new URL(page.url()).pathname;
}

test.describe("patient-centric result routes", () => {
  test("redirects a legacy role path to the patient list when no patient is selected", async ({ page }) => {
    await page.goto("/results/clinician");
    await signIn(page);

    await expect(page).toHaveURL(/\/patients$/);
    await expect(page.getByRole("heading", { name: "Patients" })).toBeVisible();
  });

  test("opens the default route for the selected patient, resolves inputs, and generates demo output", async ({ page }) => {
    const profilePath = await openPatientProfile(page, "Max Mustermann");

    await page
      .getByRole("navigation", { name: "Prediction routes" })
      .getByRole("button", { name: "Treatment resistance (demo)" })
      .click();

    await expect(page).toHaveURL(
      new RegExp(`${profilePath}/routes/treatment-resistance-demo$`)
    );
    await expect(page.getByText("Resolved from the patient record")).toBeVisible();
    await expect(page.getByText(/PHQ-9/)).toBeVisible();
    // The route's legacy medication/adherence features resolve from explicit
    // network defaults, not from a per-route form.
    await expect(page.getByText(/Sertraline dose/)).toBeVisible();
    await expect(page.getByRole("slider")).toHaveCount(0);

    const calculate = page.getByRole("button", { name: "Calculate" });
    await expect(calculate).toBeEnabled();
    await calculate.click();

    await expect(page.getByText("Feature contributions")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("button", { name: "Explain" })).toBeVisible();
  });

  test("legacy result paths re-enter the selected patient's route flow", async ({ page }) => {
    const profilePath = await openPatientProfile(page, "Max Mustermann");

    await page.goto("/results/clinician");

    await expect(page).toHaveURL(
      new RegExp(`${profilePath}/routes/treatment-resistance-demo$`)
    );
    await expect(
      page.getByRole("navigation", { name: "Prediction routes" }).getByRole("button", {
        name: "Treatment resistance (demo)"
      })
    ).toBeVisible();
  });
});
