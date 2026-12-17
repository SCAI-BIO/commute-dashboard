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
import { usePredictionRoutes } from "./usePredictionRoutes";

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

  it("loads discovery once and seeds each route from its own feature defaults", async () => {
    const { result } = renderHook(() => usePredictionRoutes(true));

    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));
    if (result.current.discovery.status !== "ready") throw new Error("not ready");

    expect(result.current.discovery.routes.map((route) => route.id)).toEqual([
      "risk-demo",
      "survival-demo"
    ]);
    expect(result.current.discovery.defaultRouteId).toBe("risk-demo");
    expect(result.current.entries["risk-demo"].values).toEqual({ phq9: 12, adherence: 75, dose: 100 });
    expect(result.current.entries["survival-demo"].values).toEqual({ age: 40, group: 0 });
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

  it("keeps per-route values and results isolated across routes", async () => {
    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    act(() => result.current.updateValue("risk-demo", "phq9", 20));
    await act(async () => {
      await result.current.predict(riskRoute);
    });
    expect(result.current.entries["risk-demo"].values.phq9).toBe(20);
    expect(result.current.entries["risk-demo"].predictionStatus).toBe("success");
    expect(result.current.entries["survival-demo"].values.age).toBe(40);
    expect(result.current.entries["survival-demo"].prediction).toBeNull();

    act(() => result.current.updateValue("survival-demo", "age", 55));
    await act(async () => {
      await result.current.predict(survivalRoute);
    });

    expect(result.current.entries["survival-demo"].values.age).toBe(55);
    expect(result.current.entries["survival-demo"].predictionStatus).toBe("success");
    // The other route's result is still intact.
    expect(result.current.entries["risk-demo"].values.phq9).toBe(20);
    expect(result.current.entries["risk-demo"].prediction).not.toBeNull();
  });

  it("clears a displayed result when an input changes so stale outputs are never reused", async () => {
    const fetchMock = routesFetchMock();
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    act(() => result.current.updateValue("risk-demo", "phq9", 20));
    await act(async () => {
      await result.current.predict(riskRoute);
    });
    expect(result.current.entries["risk-demo"].prediction).not.toBeNull();

    act(() => result.current.updateValue("risk-demo", "phq9", 5));
    expect(result.current.entries["risk-demo"].prediction).toBeNull();
    expect(result.current.entries["risk-demo"].predictionStatus).toBe("idle");

    await act(async () => {
      await result.current.predict(riskRoute);
    });
    const predictCall = fetchMock.mock.calls.filter((call) =>
      (call[0] as string).endsWith(riskRoute.endpoints.predict)
    )[1];
    expect(JSON.parse((predictCall?.[1] as RequestInit).body as string)).toEqual({
      features: { phq9: 5, adherence: 75, dose: 100 }
    });
  });

  it("drops an in-flight prediction whose inputs changed before the response arrived", async () => {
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

    act(() => result.current.updateValue("risk-demo", "phq9", 20));
    let predictionPromise: Promise<void>;
    act(() => {
      predictionPromise = result.current.predict(riskRoute);
    });
    act(() => result.current.updateValue("risk-demo", "phq9", 25));

    await act(async () => {
      resolvePredict?.(json(makeEnvelope("risk-demo", [classificationBlock])));
      await predictionPromise;
    });

    expect(result.current.entries["risk-demo"].prediction).toBeNull();
    expect(result.current.entries["risk-demo"].values.phq9).toBe(25);
  });

  it("runs explain and keeps the prediction plus existing inputs", async () => {
    const { result } = renderHook(() => usePredictionRoutes(true));
    await waitFor(() => expect(result.current.discovery.status).toBe("ready"));

    act(() => result.current.updateValue("risk-demo", "phq9", 18));
    await act(async () => {
      await result.current.predict(riskRoute);
    });
    await act(async () => {
      await result.current.explain(riskRoute);
    });

    expect(result.current.entries["risk-demo"].values.phq9).toBe(18);
    expect(result.current.entries["risk-demo"].prediction).not.toBeNull();
    expect(result.current.entries["risk-demo"].explanation).not.toBeNull();
    expect(result.current.entries["risk-demo"].explainStatus).toBe("success");
  });

  it("surfaces predict errors per route without affecting other routes", async () => {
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
      await result.current.predict(riskRoute);
    });

    expect(result.current.entries["risk-demo"].predictionStatus).toBe("error");
    expect(result.current.entries["risk-demo"].error).toContain("Model unavailable.");
    expect(result.current.entries["survival-demo"].error).toBeNull();
  });
});
