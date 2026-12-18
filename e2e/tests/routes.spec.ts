import { expect, test, type Page } from "@playwright/test";
import { E2E_AUTH_PASSWORD, E2E_AUTH_USERNAME, signIn } from "./helpers";

const COMMUTE_ROUTE_ID = "commute-ndd-demo";
const COMMUTE_ROUTE_LABEL = "NDD risk difference (demo)";
const LEGACY_ROUTE_LABEL = "Treatment resistance (demo)";

const COMMUTE_EXPOSURE_FEATURES = {
  covid_infection_severity: 3,
  months_since_covid: 12
};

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

/**
 * The seeded demo patients only carry the legacy clinical defaults. Record the
 * exposure features, then rely on the route's declared defaults for the
 * remaining inputs so the default route can auto-predict without editing every
 * profile field.
 */
async function seedCommuteExposure(page: Page, profilePath: string): Promise<void> {
  const patientId = profilePath.split("/").filter(Boolean).pop();
  const authorization = `Basic ${Buffer.from(
    `${E2E_AUTH_USERNAME}:${E2E_AUTH_PASSWORD}`
  ).toString("base64")}`;
  const response = await page.request.patch(`/api/patients/${patientId}`, {
    headers: { Authorization: authorization },
    data: { clinical_features: COMMUTE_EXPOSURE_FEATURES }
  });
  expect(response.ok()).toBeTruthy();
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
    await seedCommuteExposure(page, profilePath);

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
    await expect(resolvedInputs.getByText(/Reported COVID-19 infection severity/)).toBeVisible();
    await expect(resolvedInputs.getByText(/Body mass index/)).toBeVisible();
    // This route has no treatment-plan inputs and no per-route form fallback.
    await expect(resolvedInputs.getByText(/Sertraline dose/)).toHaveCount(0);
    await expect(page.getByRole("slider")).toHaveCount(0);
    // Predictions run automatically; Explain sits below the SHAP output.
    await expect(page.getByRole("button", { name: "Calculate" })).toHaveCount(0);
    await expect(page.getByText("Estimated NDD risk difference")).toBeVisible({
      timeout: 60_000
    });
    await expect(page.getByText("Not exposed (baseline)")).toBeVisible();
    await expect(page.getByText("With reported COVID-19")).toBeVisible();
    await expect(page.getByText("Feature contributions")).toBeVisible();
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
