import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { makeRouteInputs } from "../test/fixtures";
import { usePatientRouteInputs } from "./usePatientRouteInputs";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("usePatientRouteInputs", () => {
  it("loads the selected patient's resolved inputs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(makeRouteInputs("risk-demo", "patient-a", { phq9: 12 })))
    );

    const { result } = renderHook(() => usePatientRouteInputs("patient-a", "risk-demo"));
    await waitFor(() => expect(result.current.state.status).toBe("ready"));
    if (result.current.state.status !== "ready") throw new Error("not ready");
    expect(result.current.state.inputs.values).toEqual({ phq9: 12 });
  });

  it("marks a 404 as not-configured instead of retryable failure", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({ detail: "Route does not declare patient input mappings." }, 404))
    );

    const { result } = renderHook(() => usePatientRouteInputs("patient-a", "legacy-route"));
    await waitFor(() => expect(result.current.state.status).toBe("not-configured"));
    if (result.current.state.status !== "not-configured") throw new Error("wrong state");
    expect(result.current.state.message).toContain("does not declare patient input mappings");
  });

  it("drops a stale response after the patient changes", async () => {
    let resolveFirst: ((value: Response) => void) | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("patient-a")) {
          return new Promise<Response>((resolve) => {
            resolveFirst = resolve;
          });
        }
        return json(makeRouteInputs("risk-demo", "patient-b", { phq9: 9 }));
      })
    );

    const { result, rerender } = renderHook(
      ({ patientId }: { patientId: string }) =>
        usePatientRouteInputs(patientId, "risk-demo"),
      { initialProps: { patientId: "patient-a" } }
    );

    rerender({ patientId: "patient-b" });
    await waitFor(() => expect(result.current.state.status).toBe("ready"));
    if (result.current.state.status !== "ready") throw new Error("not ready");
    expect(result.current.state.inputs.values).toEqual({ phq9: 9 });

    await act(async () => {
      resolveFirst?.(json(makeRouteInputs("risk-demo", "patient-a", { phq9: 27 })));
    });

    expect(result.current.state.status).toBe("ready");
    if (result.current.state.status !== "ready") throw new Error("not ready");
    expect(result.current.state.inputs.values).toEqual({ phq9: 9 });
  });

  it("rejects inputs returned for a different patient", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json(makeRouteInputs("risk-demo", "someone-else", { phq9: 12 })))
    );

    const { result } = renderHook(() => usePatientRouteInputs("patient-a", "risk-demo"));
    await waitFor(() => expect(result.current.state.status).toBe("error"));
    if (result.current.state.status !== "error") throw new Error("wrong state");
    expect(result.current.state.message).toContain("different patient or route");
  });
});
