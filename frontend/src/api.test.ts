import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  buildBasicAuthHeader,
  createPatient,
  deletePatient,
  explainRoute,
  fetchPatientRouteInputs,
  fetchPatients,
  fetchPredictionRoutes,
  isNotFoundError,
  predictRoute,
  setBasicAuthHeader,
  updatePatient,
  verifyBasicAuth
} from "./api";
import {
  classificationBlock,
  makeEnvelope,
  predictionRoutesResponse,
  riskRoute
} from "./test/fixtures";

type FetchArgs = [string, RequestInit | undefined];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" }
  });
}

function authHeaderOf(init: RequestInit | undefined): string | null {
  return new Headers(init?.headers).get("Authorization");
}

describe("buildBasicAuthHeader", () => {
  it("base64-encodes username:password", () => {
    expect(buildBasicAuthHeader("test-user", "test-password")).toBe(`Basic ${btoa("test-user:test-password")}`);
  });
});

describe("auth header propagation", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    setBasicAuthHeader(null);
    fetchMock = vi.fn(async () => jsonResponse(predictionRoutesResponse));
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    setBasicAuthHeader(null);
  });

  it("omits Authorization when no header is set", async () => {
    await fetchPredictionRoutes();
    const [, init] = fetchMock.mock.calls[0] as FetchArgs;
    expect(authHeaderOf(init)).toBeNull();
  });

  it("attaches the stored header to subsequent requests", async () => {
    const header = buildBasicAuthHeader("test-user", "test-password");
    setBasicAuthHeader(header);
    await fetchPredictionRoutes();
    const [, init] = fetchMock.mock.calls[0] as FetchArgs;
    expect(authHeaderOf(init)).toBe(header);
  });

  it("verifyBasicAuth sends its explicit header even with none stored", async () => {
    const header = buildBasicAuthHeader("test-user", "test-password");
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 200 }));
    await verifyBasicAuth(header);
    const [url, init] = fetchMock.mock.calls[0] as FetchArgs;
    expect(url).toBe("/api/auth/login");
    expect(init?.method).toBe("POST");
    expect(authHeaderOf(init)).toBe(header);
  });
});

describe("prediction route API", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    setBasicAuthHeader(null);
    fetchMock = vi.fn(async () => jsonResponse(predictionRoutesResponse));
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    setBasicAuthHeader(null);
  });

  it("reads prediction route discovery", async () => {
    await expect(fetchPredictionRoutes()).resolves.toEqual(predictionRoutesResponse);
    const [url, init] = fetchMock.mock.calls[0] as FetchArgs;
    expect(url).toBe("/api/prediction-routes");
    expect(init?.method).toBeUndefined();
  });

  it("posts exactly the current form values to the route's predict endpoint", async () => {
    const envelope = makeEnvelope("risk-demo", [classificationBlock]);
    fetchMock.mockResolvedValueOnce(jsonResponse(envelope));

    await predictRoute(riskRoute, { phq9: 18, adherence: 90, dose: 150 });

    const [url, init] = fetchMock.mock.calls[0] as FetchArgs;
    expect(url).toBe("/api/prediction-routes/risk-demo/predict");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
    expect(JSON.parse(init?.body as string)).toEqual({
      features: { phq9: 18, adherence: 90, dose: 150 }
    });
  });

  it("uses the explain endpoint from discovery", async () => {
    const envelope = makeEnvelope("risk-demo", [classificationBlock]);
    fetchMock.mockResolvedValueOnce(jsonResponse(envelope));

    await explainRoute(riskRoute, { phq9: 12, adherence: 75, dose: 100 });

    const [url, init] = fetchMock.mock.calls[0] as FetchArgs;
    expect(url).toBe("/api/prediction-routes/risk-demo/explain");
    expect(init?.method).toBe("POST");
  });

  it("rejects explain when the route does not expose an endpoint", async () => {
    const routeWithoutExplain = { ...riskRoute, endpoints: { predict: riskRoute.endpoints.predict } };
    await expect(explainRoute(routeWithoutExplain, { phq9: 12 })).rejects.toThrow(
      /does not support explanations/
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("patient API", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    setBasicAuthHeader(null);
    fetchMock = vi.fn(async () => jsonResponse([]));
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    setBasicAuthHeader(null);
  });

  it("lists and creates patients", async () => {
    await fetchPatients();
    expect(fetchMock.mock.calls[0][0]).toBe("/api/patients");

    fetchMock.mockResolvedValueOnce(jsonResponse({ id: "p1" }, 201));
    await createPatient({
      first_name: "Max",
      last_name: "Mustermann",
      clinical_data: {
        date_of_birth: "1985-12-10",
        had_covid: true,
        first_covid_date: "2022-03-14"
      }
    });
    const [url, init] = fetchMock.mock.calls[1] as FetchArgs;
    expect(url).toBe("/api/patients");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(init?.body as string)).toEqual({
      first_name: "Max",
      last_name: "Mustermann",
      clinical_data: {
        date_of_birth: "1985-12-10",
        had_covid: true,
        first_covid_date: "2022-03-14"
      }
    });
  });

  it("patches partial patient updates and deletes by encoded id", async () => {
    await updatePatient("patient 1", { first_name: "Erika", clinical_features: { phq9: 9 } });
    const [patchUrl, patchInit] = fetchMock.mock.calls[0] as FetchArgs;
    expect(patchUrl).toBe("/api/patients/patient%201");
    expect(patchInit?.method).toBe("PATCH");
    expect(JSON.parse(patchInit?.body as string)).toEqual({
      first_name: "Erika",
      clinical_features: { phq9: 9 }
    });

    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await deletePatient("patient 1");
    const [deleteUrl, deleteInit] = fetchMock.mock.calls[1] as FetchArgs;
    expect(deleteUrl).toBe("/api/patients/patient%201");
    expect(deleteInit?.method).toBe("DELETE");
  });

  it("reads a route's resolved patient inputs", async () => {
    const inputs = {
      route_id: "risk-demo",
      patient_id: "p1",
      values: { phq9: 12 },
      missing: [],
      sources: { phq9: { kind: "patient_feature", id: "phq9" } }
    };
    fetchMock.mockResolvedValueOnce(jsonResponse(inputs));

    await expect(fetchPatientRouteInputs("p1", "risk demo")).resolves.toEqual(inputs);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/patients/p1/routes/risk%20demo/inputs"
    );
  });

  it("exposes 404 as a not-found ApiError", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ detail: "Route does not declare patient input mappings." }, 404)
    );

    const error = await fetchPatientRouteInputs("p1", "legacy").catch((caught) => caught);
    expect(isNotFoundError(error)).toBe(true);
    expect(error.status).toBe(404);
  });
});

describe("error handling", () => {
  beforeEach(() => setBasicAuthHeader(null));
  afterEach(() => vi.unstubAllGlobals());

  it("surfaces the backend detail on a generic error status", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ detail: "Invalid credentials." }, 401)));
    await expect(fetchPredictionRoutes()).rejects.toThrow("Backend API error (401): Invalid credentials.");
  });

  it("passes through the detail verbatim for 503 (demo budget) responses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ detail: "Daily demo budget reached." }, 503)));
    await expect(fetchPredictionRoutes()).rejects.toThrow("Daily demo budget reached.");
  });

  it("falls back to a status-only message when no detail is present", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 500 })));
    await expect(fetchPredictionRoutes()).rejects.toThrow("Backend API request failed with status 500");
  });
});
