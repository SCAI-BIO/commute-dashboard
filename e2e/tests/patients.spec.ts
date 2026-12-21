import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test.describe("patients", () => {
  test("lists the seeded demo patients and opens a profile without treatment plans", async ({ page }) => {
    await page.goto("/");
    await signIn(page);

    await expect(page.getByRole("heading", { name: "Patients" })).toBeVisible();
    await expect(page.getByRole("row", { name: /Max Mustermann/ })).toBeVisible();
    await expect(page.getByRole("row", { name: /Max Mustermann/ })).toContainText(
      /First infection/
    );
    await expect(page.getByRole("row", { name: /Erika Mustermann/ })).toBeVisible();

    await page
      .getByRole("row", { name: /Max Mustermann/ })
      .getByRole("button", { name: "Open profile" })
      .click();

    await expect(page).toHaveURL(/\/patients\/[^/]+$/);
    await expect(page.getByRole("heading", { name: "Max Mustermann" })).toBeVisible();
    await expect(page.getByLabel("First name")).toHaveValue("Max");
    await expect(page.getByLabel("Last name")).toHaveValue("Mustermann");
    // The default COMMUTE route's patient mappings make the clinical profile
    // fields available without restoring any treatment-plan UI. Sex at birth
    // lives in demographics; diagnosis is no longer a patient field. COVID
    // history is a patient-record attribute, not a route input.
    await expect(page.getByLabel(/Body mass index/)).toBeVisible();
    await expect(page.getByLabel(/Sex at birth/)).toBeVisible();
    await expect(page.getByLabel("COVID-19 history")).toHaveValue("yes");
    await expect(page.getByLabel("First COVID-19 infection date")).toHaveValue(
      "2022-03-14"
    );
    await expect(page.getByLabel("First COVID-19 infection date")).toBeEnabled();
    await expect(page.getByLabel("Diagnosis")).toHaveCount(0);
    await expect(page.getByLabel(/COVID-19 exposure/i)).toHaveCount(0);
    await expect(page.getByText(/treatment plan/i)).toHaveCount(0);
  });

  test("switching patients changes the patient used by route views", async ({ page }) => {
    await page.goto("/");
    await signIn(page);

    await page
      .getByRole("row", { name: /Max Mustermann/ })
      .getByRole("button", { name: "Open profile" })
      .click();
    await expect(page.getByRole("heading", { name: "Max Mustermann" })).toBeVisible();
    const maxPath = new URL(page.url()).pathname;

    await page.getByRole("button", { name: "All patients" }).click();
    await expect(page).toHaveURL(/\/patients$/);

    await page
      .getByRole("row", { name: /Erika Mustermann/ })
      .getByRole("button", { name: "Open profile" })
      .click();
    await expect(page.getByRole("heading", { name: "Erika Mustermann" })).toBeVisible();
    const erikaPath = new URL(page.url()).pathname;
    expect(erikaPath).not.toBe(maxPath);

    const routeNav = page.getByRole("navigation", { name: "Prediction routes" });
    await expect(
      routeNav.getByRole("button", { name: "Treatment resistance (demo)" })
    ).toHaveCount(0);
    await routeNav
      .getByRole("button", { name: "NDD risk difference (demo)" })
      .click();

    await expect(page).toHaveURL(new RegExp(`${erikaPath}/routes/commute-ndd-demo$`));
  });
});
