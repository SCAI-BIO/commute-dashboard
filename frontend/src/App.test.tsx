import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { setBasicAuthHeader } from "./api";
import {
  classificationBlock,
  makeEnvelope,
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

    if (url.endsWith("/api/prediction-routes")) {
      discoveryAttempts += 1;
      if (failDiscoveryOnce && discoveryAttempts === 1) {
        return json({ detail: "Discovery unavailable." }, 500);
      }
      return json(predictionRoutesResponse);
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

  it("loads discovered routes, calculates with the current form values, and renders the outputs", async () => {
    const fetchMock = installFetchMock({ authEnabled: false });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
    await waitFor(() => expect(pathname()).toBe("/results/risk-demo"));

    // Change a slider, then Calculate; the request must carry the new value.
    fireEvent.change(screen.getByLabelText(/PHQ-9/), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Calculate" }));

    expect(await screen.findByText("68.0%")).toBeInTheDocument();

    const predictCall = fetchMock.mock.calls.find((call) => (call[0] as string).endsWith(riskRoute.endpoints.predict));
    expect(predictCall).toBeDefined();
    expect(JSON.parse((predictCall?.[1] as RequestInit).body as string)).toEqual({
      features: { phq9: 20, adherence: 75, dose: 100 }
    });

    // Required outputs render; the optional explanation was not returned.
    expect(screen.getByText("Feature contributions")).toBeInTheDocument();
    expect(screen.queryByText("Explanation")).not.toBeInTheDocument();
  });

  it("gates on login when auth is enabled, then discovers routes with the auth header", async () => {
    const fetchMock = installFetchMock({ authEnabled: true });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Dashboard login" })).toBeInTheDocument();
    expect(fetchMock.mock.calls.some((call) => (call[0] as string).endsWith("/api/prediction-routes"))).toBe(false);

    fireEvent.change(screen.getByLabelText("Username"), { target: { value: USERNAME } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong-password" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Backend API error (401): Invalid credentials.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Password"), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
    await waitFor(() => {
      const discoveryCall = fetchMock.mock.calls.find((call) =>
        (call[0] as string).endsWith("/api/prediction-routes")
      );
      expect(discoveryCall).toBeDefined();
      expect(new Headers((discoveryCall?.[1] as RequestInit)?.headers).get("Authorization")).toBe(EXPECTED_HEADER);
    });
  });

  it("shows a retryable discovery error and recovers on retry", async () => {
    installFetchMock({ authEnabled: false, failDiscoveryOnce: true });
    render(<App />);

    expect(await screen.findByText("Prediction routes unavailable.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
  });

  it("runs the explain action and updates the page without losing inputs", async () => {
    installFetchMock({ authEnabled: false });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/PHQ-9/), { target: { value: "18" } });
    fireEvent.click(screen.getByRole("button", { name: "Calculate" }));
    expect(await screen.findByText("68.0%")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Explain" }));

    expect(await screen.findByText("Explained.")).toBeInTheDocument();
    expect(screen.getByLabelText(/PHQ-9/)).toHaveValue("18");
  });
});
