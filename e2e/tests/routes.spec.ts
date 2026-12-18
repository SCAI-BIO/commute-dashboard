import { expect, test, type Page } from "@playwright/test";
import { E2E_AUTH_PASSWORD, E2E_AUTH_USERNAME, signIn } from "./helpers";

const COMMUTE_ROUTE_ID = "commute-ndd-demo";
const COMMUTE_ROUTE_LABEL = "NDD risk difference (demo)";
const LEGACY_ROUTE_LABEL = "Treatment resistance (demo)";

const COMMUTE_PATIENT_FEATURES = {
  covid_infection_severity: 3,
  months_since_covid: 12,
  diabetes: 1,
  hypertension: 1,
  cardiovascular_disease: 0,
  chronic_kidney_disease: 0,
  immunosuppression: 0,
  bmi: 29.5,
  physical_activity_minutes_per_week: 60,
  smoking_status: 1,
  alcohol_units_per_week: 4,
  diet_quality: 1,
  cognitive_activity: 1,
  sleep_hours: 6.5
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
 * The seeded demo patients only carry the legacy clinical defaults. Populate
 * the canonical COMMUTE inputs through the API so the default route has every
 * required patient-derived value and can auto-predict.
 */
async function seedCommutePatientFeatures(page: Page, profilePath: string): Promise<void> {
  const patientId = profilePath.split("/").filter(Boolean).pop();
  const authorization = `Basic ${Buffer.from(
    `${E2E_AUTH_USERNAME}:${E2E_AUTH_PASSWORD}`
  ).toString("base64")}`;
  const response = await page.request.patch(`/api/patients/${patientId}`, {
    headers: { Authorization: authorization },
    data: { clinical_features: COMMUTE_PATIENT_FEATURES }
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
    await seedCommutePatientFeatures(page, profilePath);

    const routeNav = page.getByRole("navigation", { name: "Prediction routes" });
    await expect(
      routeNav.getByRole("button", { name: LEGACY_ROUTE_LABEL })
    ).toHaveCount(0);
    await routeNav.getByRole("button", { name: COMMUTE_ROUTE_LABEL }).click();

    await expect(page).toHaveURL(
      new RegExp(`${profilePath}/routes/${COMMUTE_ROUTE_ID}$`)
    );
    await expect(page.getByText("Resolved from the patient record")).toBeVisible();
    const resolvedInputs = page.getByRole("region", { name: "Resolved patient inputs" });
    await expect(resolvedInputs.getByText(/Reported COVID-19 infection severity/)).toBeVisible();
    await expect(resolvedInputs.getByText(/Body mass index/)).toBeVisible();
    // This route has no treatment-plan inputs and no per-route form fallback.
    await expect(resolvedInputs.getByText(/Sertraline dose/)).toHaveCount(0);
    await expect(page.getByRole("slider")).toHaveCount(0);
    // Predictions run automatically; Explain sits below the SHAP output.
    await expect(page.getByRole("button", { name: "Calculate" })).toHaveCount(0);
    await expect(page.getByText("Feature contributions")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText(/Anomaly detected|No anomaly detected/)).toBeVisible();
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
