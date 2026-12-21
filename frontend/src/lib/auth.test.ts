import { describe, expect, it } from "vitest";

import {
  getStoredSelectedPatientId,
  isLegacyResultPath,
  parseAppLocation,
  parseResultRouteId,
  parseViewParam,
  patientPath,
  patientRoutePath,
  patientsPath,
  persistSelectedPatientId,
  resultPath,
  withViewParam
} from "./auth";

describe("result-route path helpers", () => {
  it("extracts a route id from /results/{route_id}", () => {
    expect(parseResultRouteId("/results/risk-demo")).toBe("risk-demo");
    expect(parseResultRouteId("/results/risk-demo/")).toBe("risk-demo");
    expect(parseResultRouteId("/results/route%20one")).toBe("route one");
  });

  it("returns null outside result paths", () => {
    expect(parseResultRouteId("/")).toBeNull();
    expect(parseResultRouteId("/intake")).toBeNull();
    expect(parseResultRouteId("/results/a/b")).toBeNull();
  });

  it("identifies the legacy role paths", () => {
    expect(isLegacyResultPath("/results/patient")).toBe(true);
    expect(isLegacyResultPath("/results/clinician")).toBe(true);
    expect(isLegacyResultPath("/results/scientist")).toBe(true);
    expect(isLegacyResultPath("/results/risk-demo")).toBe(false);
  });

  it("builds encoded result paths", () => {
    expect(resultPath("risk demo")).toBe("/results/risk%20demo");
  });
});

describe("patient-centric path helpers", () => {
  it("builds encoded patient and route paths", () => {
    expect(patientsPath()).toBe("/patients");
    expect(patientPath("patient 1")).toBe("/patients/patient%201");
    expect(patientRoutePath("patient 1", "risk demo")).toBe(
      "/patients/patient%201/routes/risk%20demo"
    );
    expect(patientRoutePath("patient 1", "risk demo", "patient")).toBe(
      "/patients/patient%201/routes/risk%20demo?view=patient"
    );
  });

  it("parses and sets the optional route view query while preserving other params", () => {
    expect(parseViewParam("?view=patient")).toBe("patient");
    expect(parseViewParam("?view=medical&foo=bar")).toBe("medical");
    expect(parseViewParam("?view=unknown")).toBeNull();
    expect(parseViewParam("")).toBeNull();
    expect(withViewParam("/patients/p1/routes/r1", "patient")).toBe(
      "/patients/p1/routes/r1?view=patient"
    );
    expect(withViewParam("/patients/p1/routes/r1?foo=bar&view=medical", "patient")).toBe(
      "/patients/p1/routes/r1?foo=bar&view=patient"
    );
  });

  it("parses the app's client-side routes", () => {
    expect(parseAppLocation("/")).toEqual({ kind: "root" });
    expect(parseAppLocation("/patients")).toEqual({ kind: "patients" });
    expect(parseAppLocation("/patients/")).toEqual({ kind: "patients" });
    expect(parseAppLocation("/patients/p1")).toEqual({ kind: "patient", patientId: "p1" });
    expect(parseAppLocation("/patients/p1/routes/risk-demo")).toEqual({
      kind: "route",
      patientId: "p1",
      routeId: "risk-demo"
    });
    expect(parseAppLocation("/results/clinician")).toEqual({
      kind: "legacy-result",
      routeId: "clinician"
    });
    expect(parseAppLocation("/something-else")).toEqual({ kind: "unknown" });
  });

  it("decodes patient and route segments", () => {
    expect(parseAppLocation("/patients/patient%201/routes/risk%20demo")).toEqual({
      kind: "route",
      patientId: "patient 1",
      routeId: "risk demo"
    });
  });

  it("persists and clears the selected patient id", () => {
    window.sessionStorage.clear();
    expect(getStoredSelectedPatientId()).toBeNull();
    persistSelectedPatientId("p1");
    expect(getStoredSelectedPatientId()).toBe("p1");
    persistSelectedPatientId(null);
    expect(getStoredSelectedPatientId()).toBeNull();
  });
});
