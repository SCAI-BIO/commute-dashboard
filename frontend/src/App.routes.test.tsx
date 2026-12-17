import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PredictionRoutesApi } from "./hooks/usePredictionRoutes";
import type { AuthApi } from "./hooks/useAuth";
import type { DiscoveryState } from "./types";
import {
  cifBlock,
  classificationBlock,
  makeEntry,
  makeEnvelope,
  riskRoute,
  survivalRoute
} from "./test/fixtures";

const { authRef, discoveryRef } = vi.hoisted(() => ({
  authRef: { current: null as AuthApi | null },
  discoveryRef: { current: null as PredictionRoutesApi | null }
}));

vi.mock("./hooks/useAuth", () => ({
  useAuth: () => authRef.current
}));

vi.mock("./hooks/usePredictionRoutes", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./hooks/usePredictionRoutes")>();
  return {
    ...actual,
    usePredictionRoutes: () => discoveryRef.current
  };
});

vi.mock("./components/VersionBadge", () => ({ VersionBadge: () => <span>v-test</span> }));

import App from "./App";

const readyDiscovery: DiscoveryState = {
  status: "ready",
  routes: [riskRoute, survivalRoute],
  defaultRouteId: "risk-demo"
};

function auth(overrides: Partial<AuthApi> = {}): AuthApi {
  return {
    authRequired: false,
    authChecked: true,
    isAuthenticated: true,
    loginError: null,
    isLoginSubmitting: false,
    attemptLogin: vi.fn(async () => {}),
    signOut: vi.fn(),
    ...overrides
  };
}

function routesApi(
  discovery: DiscoveryState,
  overrides: Partial<PredictionRoutesApi> = {}
): PredictionRoutesApi {
  return {
    discovery,
    entries: {
      "risk-demo": makeEntry(riskRoute),
      "survival-demo": makeEntry(survivalRoute)
    },
    retry: vi.fn(),
    updateValue: vi.fn(),
    resetValues: vi.fn(),
    predict: vi.fn(async () => {}),
    explain: vi.fn(async () => {}),
    ...overrides
  };
}

function renderApp({
  authApi = auth(),
  discovery = routesApi(readyDiscovery)
}: {
  authApi?: AuthApi;
  discovery?: PredictionRoutesApi;
} = {}) {
  authRef.current = authApi;
  discoveryRef.current = discovery;
  return render(<App />);
}

describe("App discovery-driven routing", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
  });

  afterEach(() => {
    authRef.current = null;
    discoveryRef.current = null;
  });

  it("shows the login view when auth is required and the user is not signed in", () => {
    renderApp({ authApi: auth({ authRequired: true, isAuthenticated: false }) });
    expect(screen.getByRole("heading", { name: "Dashboard login" })).toBeInTheDocument();
  });

  it("shows a loading state while discovery is in flight", () => {
    renderApp({ discovery: routesApi({ status: "loading" }) });
    expect(screen.getByText("Loading prediction routes…")).toBeInTheDocument();
  });

  it("shows a retryable error state when discovery fails", () => {
    const retry = vi.fn();
    renderApp({
      discovery: routesApi({ status: "error", message: "connection refused" }, { retry })
    });
    expect(screen.getByText("Prediction routes unavailable.")).toBeInTheDocument();
    expect(screen.getByText("connection refused")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("shows an empty state when discovery returns zero routes", () => {
    renderApp({
      discovery: routesApi({ status: "ready", routes: [], defaultRouteId: null })
    });
    expect(screen.getByText("No prediction routes are enabled.")).toBeInTheDocument();
  });

  it("redirects the root path to the first enabled route", async () => {
    renderApp();
    await waitFor(() => expect(window.location.pathname).toBe("/results/risk-demo"));
    expect(screen.getByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
  });

  it("redirects legacy role paths to the first enabled route", async () => {
    window.history.pushState({}, "", "/results/clinician");
    renderApp();
    await waitFor(() => expect(window.location.pathname).toBe("/results/risk-demo"));
    expect(screen.getByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
  });

  it("shows a not-found message with a link to the first route for unknown ids", async () => {
    window.history.pushState({}, "", "/results/unknown-route");
    renderApp();

    expect(screen.getByText(/Prediction route “unknown-route” was not found/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Go to Risk demo" });
    fireEvent.click(link);

    await waitFor(() => expect(window.location.pathname).toBe("/results/risk-demo"));
    expect(screen.getByRole("heading", { name: "Risk demo" })).toBeInTheDocument();
  });

  it("renders one nav item per route from discovery order", () => {
    renderApp();
    const nav = screen.getByRole("navigation", { name: "Prediction routes" });
    const labels = Array.from(nav.querySelectorAll("button")).map((button) => button.textContent);
    expect(labels).toEqual(["Risk demo", "Survival demo"]);
  });

  it("switches routes from the sidebar and only shows that route's outputs", async () => {
    const discovery = routesApi(readyDiscovery, {
      entries: {
        "risk-demo": makeEntry(riskRoute, {
          prediction: makeEnvelope("risk-demo", [classificationBlock]),
          predictionStatus: "success"
        }),
        "survival-demo": makeEntry(survivalRoute, {
          prediction: makeEnvelope("survival-demo", [cifBlock]),
          predictionStatus: "success"
        })
      }
    });
    renderApp({ discovery });

    expect(screen.getByText("68.0%")).toBeInTheDocument();
    expect(screen.queryByText("Cumulative incidence")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Survival demo" }));

    await waitFor(() => expect(window.location.pathname).toBe("/results/survival-demo"));
    expect(screen.getByText("Cumulative incidence — Control")).toBeInTheDocument();
    expect(screen.queryByText("68.0%")).not.toBeInTheDocument();
  });
});
