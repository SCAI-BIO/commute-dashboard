import { describe, expect, it } from "vitest";

import {
  isLegacyResultPath,
  parseResultRouteId,
  resultPath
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
