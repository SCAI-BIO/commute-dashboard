import { expect, test, type Page } from "@playwright/test";
import { signIn } from "./helpers";

const COMMUTE_ROUTE_ID = "commute-ndd-demo";
const COMMUTE_ROUTE_LABEL = "NDD risk difference (demo)";
const LEGACY_ROUTE_LABEL = "Treatment resistance (demo)";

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

  test("opens the COMMUTE default route, resolves patient inputs, and generates demo output", async ({ page }) => {
    const profilePath = await openPatientProfile(page, "Max Mustermann");

    const routeNav = page.getByRole("navigation", { name: "Prediction routes" });
    await expect(
      routeNav.getByRole("button", { name: LEGACY_ROUTE_LABEL })
    ).toHaveCount(0);
    await routeNav.getByRole("button", { name: COMMUTE_ROUTE_LABEL }).click();

    await expect(page).toHaveURL(
      new RegExp(`${profilePath}/routes/${COMMUTE_ROUTE_ID}$`)
    );
    await expect(page.getByText("Resolved from the patient record")).toBeVisible();
    await expect(page.getByText("Missing inputs")).toHaveCount(0);
    const resolvedInputs = page.getByRole("region", { name: "Resolved patient inputs" });
    await expect(resolvedInputs.getByText(/Body mass index/)).toBeVisible();
    // Exposure is a fixed modeled counterfactual, not a patient input.
    await expect(resolvedInputs.getByText(/COVID-19 exposure/i)).toHaveCount(0);
    await expect(resolvedInputs.getByText(/First COVID-19 infection date/)).toHaveCount(0);
    // This route has no treatment-plan inputs and no per-route form fallback.
    await expect(resolvedInputs.getByText(/Sertraline dose/)).toHaveCount(0);
    await expect(page.getByRole("slider")).toHaveCount(0);
    // Predictions run automatically; Explain sits below the SHAP output.
    await expect(page.getByRole("button", { name: "Calculate" })).toHaveCount(0);
    await expect(page.getByText("Estimated NDD risk difference")).toBeVisible({
      timeout: 60_000
    });
    await expect(page.getByText("Not exposed (baseline)")).toBeVisible();
    await expect(page.getByText("With modeled COVID-19 exposure")).toBeVisible();
    await expect(
      page.getByText("Risk-difference feature contributions")
    ).toBeVisible();
    await expect(page.getByText(/not baseline risk alone/i)).toBeVisible();
    await expect(
      page.getByText(/bars show each clinical feature's contribution/i)
    ).toBeVisible();
    await expect(page.getByText("Modeled COVID-19 exposure severity")).toHaveCount(0);
    await expect(
      page.getByText("Modeled months since COVID-19 exposure")
    ).toHaveCount(0);
    await expect(page.getByText(/Anomaly detected|No anomaly/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Explain" })).toBeVisible();
  });

  test("legacy result paths re-enter the selected patient's default route flow", async ({ page }) => {
    const profilePath = await openPatientProfile(page, "Max Mustermann");

    await page.goto("/results/clinician");

    await expect(page).toHaveURL(
      new RegExp(`${profilePath}/routes/${COMMUTE_ROUTE_ID}$`)
    );
    const routeNav = page.getByRole("navigation", { name: "Prediction routes" });
    await expect(
      routeNav.getByRole("button", { name: COMMUTE_ROUTE_LABEL })
    ).toBeVisible();
    await expect(
      routeNav.getByRole("button", { name: LEGACY_ROUTE_LABEL })
    ).toHaveCount(0);
  });
});
