import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PredictionRoute } from "./api";
import type { PredictionRoutesApi } from "./hooks/usePredictionRoutes";
import type { PatientsApi } from "./hooks/usePatients";
import type { AuthApi } from "./hooks/useAuth";
import { SELECTED_PATIENT_STORAGE_KEY } from "./constants";
import type { DiscoveryState } from "./types";
import {
  erikaPatient,
  makeRouteInputs,
  maxPatient,
  riskRoute,
  survivalRoute
} from "./test/fixtures";

const { authRef, discoveryRef, patientsRef } = vi.hoisted(() => ({
  authRef: { current: null as AuthApi | null },
  discoveryRef: { current: null as PredictionRoutesApi | null },
  patientsRef: { current: null as PatientsApi | null }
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

vi.mock("./hooks/usePatients", () => ({
  usePatients: () => patientsRef.current
}));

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

function patientsApi(overrides: Partial<PatientsApi> = {}): PatientsApi {
  return {
    state: { status: "ready", patients: [maxPatient, erikaPatient] },
    isRefreshing: false,
    reload: vi.fn(),
    create: vi.fn(async () => maxPatient),
    update: vi.fn(async () => maxPatient),
    remove: vi.fn(async () => {}),
    ...overrides
  };
}

function routesApi(
  discovery: DiscoveryState,
  overrides: Partial<PredictionRoutesApi> = {}
): PredictionRoutesApi {
  return {
    discovery,
    entries: {},
    retry: vi.fn(),
    clearResult: vi.fn(),
    predict: vi.fn(async () => {}),
    explain: vi.fn(async () => {}),
    ...overrides
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function installResolverFetch() {
  const fetchMock = vi.fn(async (url: string) => {
    const match = /\/api\/patients\/([^/]+)\/routes\/([^/]+)\/inputs$/.exec(url);
    if (!match) throw new Error(`Unexpected fetch URL: ${url}`);
    const [, patientId, routeId] = match;
    if (routeId === "risk-demo") {
      return json(
        makeRouteInputs(routeId, patientId, { phq9: 12, adherence: 75, dose: 100 })
      );
    }
    return json(
      makeRouteInputs(routeId, patientId, { age: 40, group: 0 }, {
        sources: {
          age: { kind: "derived", from: "date_of_birth", transform: "age" },
          group: { kind: "patient_feature", id: "group" }
        }
      })
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderApp({
  authApi = auth(),
  discovery = routesApi(readyDiscovery),
  patients = patientsApi()
}: {
  authApi?: AuthApi;
  discovery?: PredictionRoutesApi;
  patients?: PatientsApi;
} = {}) {
  authRef.current = authApi;
  discoveryRef.current = discovery;
  patientsRef.current = patients;
  return render(<App />);
}

describe("App patient-centric routing", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.history.pushState({}, "", "/");
    installResolverFetch();
  });

  afterEach(() => {
    authRef.current = null;
    discoveryRef.current = null;
    patientsRef.current = null;
    vi.unstubAllGlobals();
  });

  it("shows the login view when auth is required and the user is not signed in", () => {
    renderApp({ authApi: auth({ authRequired: true, isAuthenticated: false }) });
    expect(screen.getByRole("heading", { name: "Dashboard login" })).toBeInTheDocument();
  });

  it("redirects the root path to the patient list when no patient is selected", async () => {
    renderApp();
    await waitFor(() => expect(window.location.pathname).toBe("/patients"));
    expect(screen.getByRole("heading", { name: "Patients" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Max Mustermann/ })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Erika Mustermann/ })).toBeInTheDocument();
  });

  it("restores a stored patient selection at the root path", async () => {
    window.sessionStorage.setItem(SELECTED_PATIENT_STORAGE_KEY, maxPatient.id);
    renderApp();

    await waitFor(() => expect(window.location.pathname).toBe(`/patients/${maxPatient.id}`));
    expect(screen.getByRole("heading", { name: "Max Mustermann" })).toBeInTheDocument();
  });

  it("opens a patient profile from the list and derives clinical fields from route mappings", async () => {
    renderApp();
    await screen.findByRole("heading", { name: "Patients" });

    const row = screen.getByRole("row", { name: /Max Mustermann/ });
    fireEvent.click(within(row).getByRole("button", { name: "Open profile" }));

    await waitFor(() => expect(window.location.pathname).toBe(`/patients/${maxPatient.id}`));
    expect(await screen.findByRole("heading", { name: "Max Mustermann" })).toBeInTheDocument();
    expect(await screen.findByText("Clinical features")).toBeInTheDocument();
    expect(await screen.findByLabelText(/PHQ-9/)).toBeInTheDocument();
    expect(window.sessionStorage.getItem(SELECTED_PATIENT_STORAGE_KEY)).toBe(maxPatient.id);
  });

  it("creates a patient, selects it, and opens the profile", async () => {
    const created = {
      ...maxPatient,
      id: "patient-new",
      first_name: "New",
      last_name: "Patient"
    };
    const create = vi.fn(async () => created);
    renderApp({
      patients: patientsApi({
        state: { status: "ready", patients: [maxPatient, erikaPatient, created] },
        create
      })
    });

    await screen.findByRole("heading", { name: "Patients" });
    fireEvent.click(screen.getByRole("button", { name: "Add New Patient" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "New" } });
    fireEvent.change(screen.getByLabelText("Last name"), { target: { value: "Patient" } });
    fireEvent.change(screen.getByLabelText("Date of birth"), { target: { value: "1980-01-02" } });
    fireEvent.change(screen.getByLabelText("COVID-19 history"), { target: { value: "yes" } });
    fireEvent.click(screen.getByRole("button", { name: "Create patient" }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(window.location.pathname).toBe("/patients/patient-new"));
    expect(window.sessionStorage.getItem(SELECTED_PATIENT_STORAGE_KEY)).toBe("patient-new");
  });

  it("does not open a route without a selected patient", async () => {
    renderApp();
    await screen.findByRole("heading", { name: "Patients" });

    fireEvent.click(screen.getByRole("button", { name: "Risk demo" }));
    await waitFor(() => expect(window.location.pathname).toBe("/patients"));
  });

  it("opens a route for the selected patient and shows only resolved inputs", async () => {
    window.history.pushState({}, "", `/patients/${maxPatient.id}/routes/risk-demo`);
    renderApp();

    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
    expect(screen.getByText("12 points")).toBeInTheDocument();
    // Results run automatically; there is no per-route calculate action.
    expect(screen.queryByRole("button", { name: "Calculate" })).not.toBeInTheDocument();
    const main = screen.getByRole("main");
    expect(main.querySelectorAll("input, select, textarea")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /Reset/ })).not.toBeInTheDocument();
  });

  it("switches routes from the sidebar and uses the selected patient in the URL", async () => {
    window.history.pushState({}, "", `/patients/${maxPatient.id}/routes/risk-demo`);
    renderApp();
    await screen.findByText("Resolved from the patient record");

    fireEvent.click(screen.getByRole("button", { name: "Survival demo" }));

    await waitFor(() =>
      expect(window.location.pathname).toBe(
        `/patients/${maxPatient.id}/routes/survival-demo`
      )
    );
    expect(await screen.findByText("40 years")).toBeInTheDocument();
    expect(screen.queryByText("12 points")).not.toBeInTheDocument();
  });

  it("switching patients changes the patient used by route views", async () => {
    window.history.pushState({}, "", `/patients/${maxPatient.id}/routes/risk-demo`);
    renderApp();
    await screen.findByText("Resolved from the patient record");

    fireEvent.click(screen.getByRole("button", { name: "Patients" }));
    await waitFor(() => expect(window.location.pathname).toBe("/patients"));

    const erikaRow = screen.getByRole("row", { name: /Erika Mustermann/ });
    fireEvent.click(within(erikaRow).getByRole("button", { name: "Open profile" }));
    await waitFor(() => expect(window.location.pathname).toBe(`/patients/${erikaPatient.id}`));

    const routeNav = screen.getByRole("navigation", { name: "Prediction routes" });
    fireEvent.click(within(routeNav).getByRole("button", { name: "Risk demo" }));
    await waitFor(() =>
      expect(window.location.pathname).toBe(
        `/patients/${erikaPatient.id}/routes/risk-demo`
      )
    );
    expect(window.sessionStorage.getItem(SELECTED_PATIENT_STORAGE_KEY)).toBe(erikaPatient.id);
  });

  it("redirects a legacy role path to the selected patient's default route", async () => {
    window.sessionStorage.setItem(SELECTED_PATIENT_STORAGE_KEY, maxPatient.id);
    window.history.pushState({}, "", "/results/clinician");
    renderApp();

    await waitFor(() =>
      expect(window.location.pathname).toBe(`/patients/${maxPatient.id}/routes/risk-demo`)
    );
    expect(await screen.findByText("Resolved from the patient record")).toBeInTheDocument();
  });

  it("redirects a legacy route path to the patient route flow", async () => {
    window.sessionStorage.setItem(SELECTED_PATIENT_STORAGE_KEY, maxPatient.id);
    window.history.pushState({}, "", "/results/survival-demo");
    renderApp();

    await waitFor(() =>
      expect(window.location.pathname).toBe(
        `/patients/${maxPatient.id}/routes/survival-demo`
      )
    );
  });

  it("sends a legacy result path without a selected patient to the patient list", async () => {
    window.history.pushState({}, "", "/results/clinician");
    renderApp();

    await waitFor(() => expect(window.location.pathname).toBe("/patients"));
    expect(await screen.findByRole("heading", { name: "Patients" })).toBeInTheDocument();
  });

  it("deep-links and switches between configured route views via the URL query", async () => {
    const bothViewsRoute: PredictionRoute = {
      ...riskRoute,
      views: ["medical", "patient"],
      patient_view: {
        introduction: "Plain-language route introduction.",
        result_explanation: "Plain-language result explanation."
      }
    };
    const predict = vi.fn(async () => {});
    window.history.pushState(
      {},
      "",
      `/patients/${maxPatient.id}/routes/risk-demo?view=patient`
    );
    renderApp({
      discovery: routesApi(
        {
          status: "ready",
          routes: [bothViewsRoute, survivalRoute],
          defaultRouteId: "risk-demo"
        },
        { predict }
      )
    });

    expect(
      await screen.findByRole("heading", { name: "Welcome, Max." })
    ).toBeInTheDocument();
    expect(
      screen.getByText("Plain-language route introduction.")
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Resolved from the patient record")
    ).not.toBeInTheDocument();
    await waitFor(() => expect(predict).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: "Medical" }));

    expect(
      await screen.findByText("Resolved from the patient record")
    ).toBeInTheDocument();
    expect(window.location.pathname).toBe(
      `/patients/${maxPatient.id}/routes/risk-demo`
    );
    expect(window.location.search).toBe("?view=medical");
    expect(predict).toHaveBeenCalledTimes(1);
  });

  it("falls back to the first configured view for an unknown view query", async () => {
    const bothViewsRoute: PredictionRoute = {
      ...riskRoute,
      views: ["medical", "patient"],
      patient_view: {
        introduction: "Plain-language route introduction.",
        result_explanation: "Plain-language result explanation."
      }
    };
    window.history.pushState(
      {},
      "",
      `/patients/${maxPatient.id}/routes/risk-demo?view=not-a-view`
    );
    renderApp({
      discovery: routesApi({
        status: "ready",
        routes: [bothViewsRoute],
        defaultRouteId: "risk-demo"
      })
    });

    expect(
      await screen.findByText("Resolved from the patient record")
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Welcome, Max." })
    ).not.toBeInTheDocument();
  });

  it("shows a not-found route message with a link to the first route", async () => {
    window.history.pushState({}, "", `/patients/${maxPatient.id}/routes/unknown-route`);
    renderApp();

    expect(await screen.findByText(/Prediction route “unknown-route” was not found/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Go to Risk demo" }));

    await waitFor(() =>
      expect(window.location.pathname).toBe(`/patients/${maxPatient.id}/routes/risk-demo`)
    );
  });

  it("keeps discovery loading and error states", async () => {
    window.history.pushState({}, "", `/patients/${maxPatient.id}/routes/risk-demo`);
    const { unmount } = renderApp({ discovery: routesApi({ status: "loading" }) });
    expect(screen.getByText("Loading prediction routes…")).toBeInTheDocument();
    unmount();

    const retry = vi.fn();
    renderApp({
      discovery: routesApi({ status: "error", message: "connection refused" }, { retry })
    });
    expect(await screen.findByText("Prediction routes unavailable.")).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("main")).getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("shows the empty discovery state on a route page", async () => {
    window.history.pushState({}, "", `/patients/${maxPatient.id}/routes/risk-demo`);
    renderApp({
      discovery: routesApi({ status: "ready", routes: [], defaultRouteId: null })
    });
    expect((await screen.findAllByText("No prediction routes are enabled.")).length).toBeGreaterThan(0);
  });

  it("renders the patient list error state without blocking the shell", async () => {
    renderApp({
      patients: patientsApi({
        state: { status: "error", message: "patients unavailable" }
      })
    });
    await waitFor(() => expect(window.location.pathname).toBe("/patients"));
    expect(screen.getByText(/Couldn't load patients/)).toBeInTheDocument();
    expect(screen.getByText(/patients unavailable/)).toBeInTheDocument();
  });
});
