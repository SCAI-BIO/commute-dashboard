import { describe, expect, it } from "vitest";

import type { PredictionRoute } from "../api";
import {
  makeRouteInputs,
  maxPatient,
  riskRoute,
  survivalRoute
} from "../test/fixtures";
import {
  derivePatientFeatureFields,
  formatFeatureValue,
  patientFeatureValue,
  resolvedValuesForRoute
} from "./patientFeatures";

const aliasRoute: PredictionRoute = {
  id: "alias-route",
  label: "Alias route",
  features: [
    {
      id: "sex",
      label: "Sex",
      dtype: "categorical",
      default: 0,
      options: [
        { value: 0, label: "Male" },
        { value: 1, label: "Female" }
      ],
      widget: "select"
    },
    {
      id: "months",
      label: "Months since COVID",
      dtype: "numeric",
      default: 0,
      min: 0,
      max: 36,
      step: 1,
      widget: "number"
    }
  ],
  outputs: [],
  endpoints: { predict: "/api/prediction-routes/alias-route/predict" }
};

describe("derivePatientFeatureFields", () => {
  it("dedupes by canonical source id and prefers identity metadata", () => {
    const fields = derivePatientFeatureFields([
      {
        route: aliasRoute,
        inputs: makeRouteInputs("alias-route", maxPatient.id, {}, {
          sources: {
            sex: { kind: "patient_feature", id: "sex_at_birth" },
            months: { kind: "patient_feature", id: "months_since_covid" }
          }
        })
      },
      {
        route: riskRoute,
        inputs: makeRouteInputs("risk-demo", maxPatient.id, {}, {
          sources: {
            phq9: { kind: "patient_feature", id: "phq9" },
            adherence: { kind: "patient_feature", id: "adherence" },
            dose: { kind: "patient_feature", id: "dose" }
          }
        })
      },
      {
        route: survivalRoute,
        inputs: makeRouteInputs("survival-demo", maxPatient.id, {}, {
          sources: {
            age: { kind: "derived", from: "date_of_birth", transform: "age" },
            group: { kind: "patient_feature", id: "group" }
          }
        })
      }
    ]);

    expect(fields.map((field) => field.canonicalId)).toEqual([
      "sex_at_birth",
      "months_since_covid",
      "phq9",
      "adherence",
      "dose",
      "group"
    ]);
    // age is derived, so it must never become an editable stored feature.
    expect(fields.some((field) => field.canonicalId === "age")).toBe(false);
    expect(fields[0].routeIds).toEqual(["alias-route"]);
  });

  it("uses identity presentation and widens bounds/options across routes", () => {
    const broadRoute: PredictionRoute = {
      ...aliasRoute,
      id: "broad-route",
      features: [
        {
          id: "sex_at_birth",
          label: "Sex at birth",
          dtype: "categorical",
          default: 0,
          options: [
            { value: 0, label: "Male" },
            { value: 1, label: "Female" },
            { value: 2, label: "Other" }
          ],
          widget: "select"
        },
        {
          id: "months_since_covid",
          label: "Months since COVID",
          dtype: "numeric",
          default: 0,
          min: 0,
          max: 48,
          step: 2,
          widget: "number"
        }
      ],
      endpoints: { predict: "/api/prediction-routes/broad-route/predict" }
    };

    const fields = derivePatientFeatureFields([
      {
        route: aliasRoute,
        inputs: makeRouteInputs("alias-route", maxPatient.id, {}, {
          sources: {
            sex: { kind: "patient_feature", id: "sex_at_birth" },
            months: { kind: "patient_feature", id: "months_since_covid" }
          }
        })
      },
      {
        route: broadRoute,
        inputs: makeRouteInputs("broad-route", maxPatient.id, {}, {
          sources: {
            sex_at_birth: { kind: "patient_feature", id: "sex_at_birth" },
            months_since_covid: { kind: "patient_feature", id: "months_since_covid" }
          }
        })
      }
    ]);

    const sex = fields.find((field) => field.canonicalId === "sex_at_birth")!;
    expect(sex.label).toBe("Sex at birth");
    expect(sex.options?.map((option) => option.value)).toEqual([0, 1, 2]);
    expect(sex.routeIds).toEqual(["alias-route", "broad-route"]);

    const months = fields.find((field) => field.canonicalId === "months_since_covid")!;
    expect(months.max).toBe(48);
    expect(months.step).toBe(1);
  });

  it("skips demographic, derived, default, and provider-resolver sources", () => {
    const fields = derivePatientFeatureFields([
      {
        route: riskRoute,
        inputs: makeRouteInputs("risk-demo", maxPatient.id, {}, {
          sources: {
            phq9: { kind: "derived", from: "date_of_birth", transform: "age" },
            adherence: { kind: "default", value: 75 },
            dose: { kind: "patient_feature", id: "date_of_birth" }
          }
        })
      }
    ]);

    expect(fields).toEqual([]);
  });
});

describe("resolvedValuesForRoute", () => {
  it("includes only declared features with a resolved numeric value", () => {
    const values = resolvedValuesForRoute(
      riskRoute,
      makeRouteInputs("risk-demo", maxPatient.id, {
        phq9: 18,
        adherence: 90,
        dose: 100,
        unexpected: 4
      })
    );

    expect(values).toEqual({ phq9: 18, adherence: 90, dose: 100 });
  });

  it("never substitutes route defaults for missing values", () => {
    const values = resolvedValuesForRoute(
      riskRoute,
      makeRouteInputs("risk-demo", maxPatient.id, { phq9: 18 })
    );

    expect(values).toEqual({ phq9: 18 });
  });
});

describe("formatFeatureValue and patientFeatureValue", () => {
  it("formats categorical labels and numeric units", () => {
    expect(formatFeatureValue(riskRoute.features[0], 12)).toBe("12 points");
    expect(formatFeatureValue(riskRoute.features[1], 75)).toBe("Moderate");
    expect(formatFeatureValue(riskRoute.features[1], 999)).toBe("999");
  });

  it("reads stored canonical values from the patient record", () => {
    expect(patientFeatureValue(maxPatient, "phq9")).toBe(18);
    expect(patientFeatureValue(maxPatient, "not-recorded")).toBeUndefined();
  });
});
