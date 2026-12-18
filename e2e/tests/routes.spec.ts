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

  test("opens a discovered route for the selected patient and handles a route without patient mappings", async ({ page }) => {
    const profilePath = await openPatientProfile(page, "Max Mustermann");

    await page
      .getByRole("navigation", { name: "Prediction routes" })
      .getByRole("button", { name: "Treatment resistance (demo)" })
      .click();

    await expect(page).toHaveURL(
      new RegExp(`${profilePath}/routes/treatment-resistance-demo$`)
    );
    await expect(page.getByText("This route does not declare patient inputs.")).toBeVisible();
    // No per-route form fallback and no calculate action for this route.
    await expect(page.getByRole("button", { name: "Calculate" })).toHaveCount(0);
    await expect(page.getByRole("slider")).toHaveCount(0);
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
