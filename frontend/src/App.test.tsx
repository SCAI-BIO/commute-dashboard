import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { setBasicAuthHeader } from "./api";
import { SELECTED_PATIENT_STORAGE_KEY } from "./constants";
import {
  classificationBlock,
  makeEnvelope,
  makeRouteInputs,
  maxPatient,
  predictionRoutesResponse,
  riskRoute,
  shapBlock
} from "./test/fixtures";

const USERNAME = "dashboard-user";
const PASSWORD = "test-password";
const EXPECTED_HEADER = `Basic ${btoa(`${USERNAME}:${PASSWORD}`)}`;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

type FetchMockOptions = {
  authEnabled: boolean;
  failDiscoveryOnce?: boolean;
};

function installFetchMock({ authEnabled, failDiscoveryOnce = false }: FetchMockOptions) {
  let discoveryAttempts = 0;
  const predictEnvelope = makeEnvelope("risk-demo", [classificationBlock, shapBlock]);
  const explainEnvelope = makeEnvelope("risk-demo", [
    classificationBlock,
    shapBlock,
    { type: "text_explanation", id: "explanation", label: "Explanation", value: "Explained." }
  ]);

  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const auth = new Headers(init?.headers).get("Authorization");
    if (url.endsWith("/api/auth/status")) return json({ auth_enabled: authEnabled });
    if (url.endsWith("/api/version")) return json({ version: "test-version" });
    if (url.endsWith("/api/auth/login")) {
      return auth === EXPECTED_HEADER ? new Response(null, { status: 200 }) : json({ detail: "Invalid credentials." }, 401);
    }
    if (authEnabled && auth !== EXPECTED_HEADER) return json({ detail: "Invalid credentials." }, 401);

    if (url.endsWith("/api/patients")) return json([maxPatient]);
    if (url.endsWith("/api/prediction-routes")) {
      discoveryAttempts += 1;
      if (failDiscoveryOnce && discoveryAttempts === 1) {
        return json({ detail: "Discovery unavailable." }, 500);
      }
      return json(predictionRoutesResponse);
    }

    const inputMatch = /\/api\/patients\/([^/]+)\/routes\/([^/]+)\/inputs$/.exec(url);
    if (inputMatch) {
      const [, patientId, routeId] = inputMatch;
      if (routeId === "risk-demo") {
        return json(makeRouteInputs(routeId, patientId, { phq9: 12, adherence: 75, dose: 100 }));
      }
      return json(
        makeRouteInputs(routeId, patientId, { age: 40, group: 0 }, {
          sources: {
            age: { kind: "derived", from: "date_of_birth", transform: "age" },
            group: { kind: "patient_feature", id: "group" }
          }
        })
      );
    }

    if (url.endsWith(riskRoute.endpoints.predict)) return json(predictEnvelope);
    if (url.endsWith(riskRoute.endpoints.explain as string)) return json(explainEnvelope);
    throw new Error(`Unexpected fetch URL: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function pathname(): string {
  return window.location.pathname;
}

function openRiskRoute() {
  window.sessionStorage.setItem(SELECTED_PATIENT_STORAGE_KEY, maxPatient.id);
  window.history.pushState({}, "", `/patients/${maxPatient.id}/routes/risk-demo`);
}

describe("App", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.pushState({}, "", "/");
    setBasicAuthHeader(null);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    setBasicAuthHeader(null);
  });

  it("loads patients and lands on the patient list at the root path", async () => {
    installFetchMock({ authEnabled: false });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Patients" })).toBeInTheDocument();
    await waitFor(() => expect(pathname()).toBe("/patients"));
    expect(screen.getByRole("row", { name: /Max Mustermann/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();
  });

  it("gates on login when auth is enabled, then loads patients with the auth header", async () => {
    const fetchMock = installFetchMock({ authEnabled: true });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Dashboard login" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.some((call) => (call[0] as string).endsWith("/api/patients"))).toBe(false);

    fireEvent.change(screen.getByLabelText("Username"), { target: { value: USERNAME } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong-password" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Backend API error (401): Invalid credentials.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Password"), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Patients" })).toBeInTheDocument();
    await waitFor(() => {
      const patientCall = fetchMock.mock.calls.find((call) =>
        (call[0] as string).endsWith("/api/patients")
      );
      expect(patientCall).toBeDefined();
      expect(new Headers((patientCall?.[1] as RequestInit)?.headers).get("Authorization")).toBe(EXPECTED_HEADER);
    });
  });

  it("runs the prediction automatically with the resolver values and renders the route outputs", async () => {
    openRiskRoute();
    const fetchMock = installFetchMock({ authEnabled: false });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();

    // No per-route form controls: only the resolved values are shown.
    expect(screen.getByRole("main").querySelectorAll("input, select, textarea")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();

    expect(await screen.findByText("68.0%")).toBeInTheDocument();
    await waitFor(() => {
      const predictCall = fetchMock.mock.calls.find((call) =>
        (call[0] as string).endsWith(riskRoute.endpoints.predict)
      );
      expect(predictCall).toBeDefined();
      expect(JSON.parse((predictCall?.[1] as RequestInit).body as string)).toEqual({
        features: { phq9: 12, adherence: 75, dose: 100 }
      });
    });
    expect(screen.getByText("Feature contributions")).toBeInTheDocument();
  });

  it("runs explain without losing the resolved inputs", async () => {
    openRiskRoute();
    installFetchMock({ authEnabled: false });
    render(<App />);

    await screen.findByText("Resolved from the patient record");
    expect(await screen.findByText("68.0%")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Explain" }));

    expect(await screen.findByText("Explained.")).toBeInTheDocument();
    expect(screen.getByText("12 points")).toBeInTheDocument();
  });

  it("shows a retryable discovery error and recovers on retry", async () => {
    openRiskRoute();
    installFetchMock({ authEnabled: false, failDiscoveryOnce: true });
    render(<App />);

    expect(await screen.findByText("Prediction routes unavailable.")).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("main")).getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
  });

  it("opens the patient profile from the list", async () => {
    installFetchMock({ authEnabled: false });
    render(<App />);

    await screen.findByRole("heading", { name: "Patients" });
    fireEvent.click(screen.getByRole("button", { name: "Open profile" }));

    await waitFor(() => expect(pathname()).toBe(`/patients/${maxPatient.id}`));
    expect(await screen.findByRole("heading", { name: "Max Mustermann" })).toBeInTheDocument();
    expect(await screen.findByText("Clinical features")).toBeInTheDocument();
  });
});
