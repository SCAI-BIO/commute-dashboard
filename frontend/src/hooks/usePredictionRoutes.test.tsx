import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  classificationBlock,
  explanationBlock,
  makeEnvelope,
  predictionRoutesResponse,
  riskRoute,
  survivalRoute
} from "../test/fixtures";
import { routeEntryKey, usePredictionRoutes } from "./usePredictionRoutes";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function routesFetchMock() {
  return vi.fn(async (url: string, _init?: RequestInit) => {
    if (url.endsWith("/api/prediction-routes")) return json(predictionRoutesResponse);
    if (url.endsWith(riskRoute.endpoints.predict)) {
      return json(makeEnvelope("risk-demo", [classificationBlock]));
    }
    if (url.endsWith(survivalRoute.endpoints.predict)) {
      return json(
        makeEnvelope("survival-demo", [
          {
            type: "cif_curve",
            id: "cif",
            label: "Cumulative incidence",
            value: { time: [0, 1], values: [0, 0.1] }
          }
        ])
      );
    }
    if (url.endsWith(riskRoute.endpoints.explain as string)) {
      return json(makeEnvelope("risk-demo", [classificationBlock, explanationBlock]));
    }
    throw new Error(`Unexpected fetch URL: ${url}`);
  });
}

describe("usePredictionRoutes", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", routesFetchMock());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("loads discovery without owning per-route input values", async () => {
    const { result } = renderHook(() => usePredictionRoutes(true));

    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));
    if (result.current.discovery.status !== "ready") throw new Error("not ready");

    expect(result.current.discovery.routes.map((route) => route.id)).toEqual([
      "risk-demo",
      "survival-demo"
    ]);
    expect(result.current.discovery.defaultRouteId).toBe("risk-demo");
    expect(result.current.entries).toEqual({});
    expect("updateValue" in result.current).toBe(false);
    expect("resetValues" in result.current).toBe(false);
  });

  it("exposes a retryable discovery error", async () => {
    let attempts = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/api/prediction-routes")) {
          attempts += 1;
          if (attempts === 1) return json({ detail: "Discovery unavailable." }, 500);
          return json(predictionRoutesResponse);
        }
        throw new Error(`Unexpected fetch URL: ${url}`);
      })
    );

    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("error"));

    act(() => result.current.retry());
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));
  });

  it("posts the resolved patient values and scopes results by patient and route", async () => {
    const fetchMock = routesFetchMock();
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    await act(async () => {
      await result.current.predict(riskRoute, "patient-a", { phq9: 20, adherence: 75, dose: 100 });
    });

    const key = routeEntryKey("patient-a", "risk-demo");
    expect(result.current.entries[key].predictionStatus).toBe("success");
    expect(result.current.entries[key].prediction).not.toBeNull();
    expect(result.current.entries[routeEntryKey("patient-b", "risk-demo")]).toBeUndefined();

    const predictCall = fetchMock.mock.calls.find((call) =>
      (call[0] as string).endsWith(riskRoute.endpoints.predict)
    );
    expect(JSON.parse((predictCall?.[1] as RequestInit).body as string)).toEqual({
      features: { phq9: 20, adherence: 75, dose: 100 }
    });
  });

  it("clears a displayed result when the resolver inputs change", async () => {
    const fetchMock = routesFetchMock();
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    await act(async () => {
      await result.current.predict(riskRoute, "patient-a", { phq9: 12, adherence: 75, dose: 100 });
    });
    const key = routeEntryKey("patient-a", "risk-demo");
    expect(result.current.entries[key].prediction).not.toBeNull();

    act(() => result.current.clearResult("patient-a", "risk-demo"));
    expect(result.current.entries[key].prediction).toBeNull();
    expect(result.current.entries[key].predictionStatus).toBe("idle");
  });

  it("drops an in-flight prediction whose patient inputs changed before it returned", async () => {
    let resolvePredict: ((value: Response) => void) | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/api/prediction-routes")) return json(predictionRoutesResponse);
        if (url.endsWith(riskRoute.endpoints.predict)) {
          return new Promise<Response>((resolve) => {
            resolvePredict = resolve;
          });
        }
        throw new Error(`Unexpected fetch URL: ${url}`);
      })
    );

    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    let predictionPromise: Promise<void>;
    act(() => {
      predictionPromise = result.current.predict(riskRoute, "patient-a", {
        phq9: 12,
        adherence: 75,
        dose: 100
      });
    });
    act(() => result.current.clearResult("patient-a", "risk-demo"));

    await act(async () => {
      resolvePredict?.(json(makeEnvelope("risk-demo", [classificationBlock])));
      await predictionPromise;
    });

    expect(result.current.entries[routeEntryKey("patient-a", "risk-demo")].prediction).toBeNull();
  });

  it("runs explain for the same patient/route and keeps the prediction", async () => {
    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    await act(async () => {
      await result.current.predict(riskRoute, "patient-a", { phq9: 18, adherence: 75, dose: 100 });
    });
    await act(async () => {
      await result.current.explain(riskRoute, "patient-a", { phq9: 18, adherence: 75, dose: 100 });
    });

    const entry = result.current.entries[routeEntryKey("patient-a", "risk-demo")];
    expect(entry.prediction).not.toBeNull();
    expect(entry.explanation).not.toBeNull();
    expect(entry.explainStatus).toBe("success");
  });

  it("surfaces predict errors per patient/route without affecting others", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/api/prediction-routes")) return json(predictionRoutesResponse);
        if (url.endsWith(riskRoute.endpoints.predict)) {
          return json({ detail: "Model unavailable." }, 500);
        }
        throw new Error(`Unexpected fetch URL: ${url}`);
      })
    );

    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    await act(async () => {
      await result.current.predict(riskRoute, "patient-a", { phq9: 12, adherence: 75, dose: 100 });
    });

    expect(result.current.entries[routeEntryKey("patient-a", "risk-demo")].predictionStatus).toBe("error");
    expect(result.current.entries[routeEntryKey("patient-a", "risk-demo")].error).toContain("Model unavailable.");
    expect(result.current.entries[routeEntryKey("patient-b", "risk-demo")]).toBeUndefined();
  });
});
