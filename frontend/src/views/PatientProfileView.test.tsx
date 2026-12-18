import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PatientProvider, type PatientApi } from "../context/PatientContext";
import {
  erikaPatient,
  makeRouteInputs,
  maxPatient,
  riskRoute,
  survivalRoute
} from "../test/fixtures";
import { PatientProfileView } from "./PatientProfileView";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function patientApi(overrides: Partial<PatientApi> = {}): PatientApi {
  return {
    state: { status: "ready", patients: [maxPatient, erikaPatient] },
    isRefreshing: false,
    reload: vi.fn(),
    selectedPatientId: maxPatient.id,
    selectedPatient: maxPatient,
    selectPatient: vi.fn(),
    create: vi.fn(async () => maxPatient),
    update: vi.fn(async () => maxPatient),
    remove: vi.fn(async () => {}),
    ...overrides
  };
}

function installResolverFetch(
  handler?: (routeId: string, patientId: string) => Response
) {
  const fetchMock = vi.fn(async (url: string) => {
    const match = /\/api\/patients\/([^/]+)\/routes\/([^/]+)\/inputs$/.exec(url);
    if (!match) throw new Error(`Unexpected fetch URL: ${url}`);
    const [, patientId, routeId] = match;
    if (handler) return handler(routeId, patientId);
    if (routeId === "risk-demo") {
      return json(
        makeRouteInputs(routeId, patientId, { phq9: 18, adherence: 75, dose: 100 }, {
          sources: {
            phq9: { kind: "patient_feature", id: "phq9" },
            adherence: { kind: "patient_feature", id: "adherence" },
            dose: { kind: "patient_feature", id: "dose" }
          }
        })
      );
    }
    return json(
      makeRouteInputs(routeId, patientId, { age: 41, group: 0 }, {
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

function renderProfile(
  api: PatientApi = patientApi(),
  overrides: Partial<Parameters<typeof PatientProfileView>[0]> = {}
) {
  const onBack = vi.fn();
  const onOpenRoute = vi.fn();
  render(
    <PatientProvider value={api}>
      <PatientProfileView
        patientId={maxPatient.id}
        routes={[riskRoute, survivalRoute]}
        onBack={onBack}
        onOpenRoute={onOpenRoute}
        {...overrides}
      />
    </PatientProvider>
  );
  return { api, onBack, onOpenRoute };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("PatientProfileView", () => {
  it("renders demographics and route-derived clinical fields without treatment plans", async () => {
    const fetchMock = installResolverFetch();
    renderProfile();

    expect(screen.getByRole("heading", { name: "Max Mustermann" })).toBeInTheDocument();
    expect(screen.getByLabelText("First name")).toHaveValue("Max");
    expect(screen.getByLabelText("Last name")).toHaveValue("Mustermann");
    expect(screen.getByLabelText("Date of birth")).toHaveValue("1985-12-10");
    expect(screen.getByLabelText("Diagnosis")).toHaveValue(
      "F33.1 — Major depressive disorder, recurrent, moderate"
    );

    expect(await screen.findByLabelText(/PHQ-9/)).toBeInTheDocument();
    expect(screen.getByLabelText("Adherence")).toBeInTheDocument();
    expect(screen.getByLabelText(/Dose/)).toBeInTheDocument();
    expect(screen.getByLabelText("Group")).toBeInTheDocument();
    // Derived age is shown for the route, never stored as an editable feature.
    expect(screen.queryByLabelText(/Age/)).not.toBeInTheDocument();

    expect(screen.queryByText(/treatment plan/i)).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.every((call) => !String(call[0]).includes("treatment-plans"))).toBe(true);
  });

  it("saves demographics and only the edited clinical values through the patient API", async () => {
    installResolverFetch();
    const update = vi.fn(async () => maxPatient);
    renderProfile(patientApi({ update }));

    const phq9 = await screen.findByLabelText(/PHQ-9/);
    expect(phq9).toHaveValue("18");

    fireEvent.change(phq9, { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update).toHaveBeenCalledWith(maxPatient.id, {
      first_name: "Max",
      last_name: "Mustermann",
      date_of_birth: "1985-12-10",
      diagnosis: "F33.1 — Major depressive disorder, recurrent, moderate",
      clinical_features: { phq9: 20 }
    });
    expect(await screen.findByText("Patient saved.")).toBeInTheDocument();
  });

  it("does not write a route default for a value the patient has not recorded", async () => {
    installResolverFetch();
    const update = vi.fn(async () => maxPatient);
    renderProfile(patientApi({ update }));

    // Adherence has no stored patient value; the form shows the route default
    // for context but saves nothing unless the user edits it.
    const adherence = await screen.findByLabelText("Adherence");
    expect(adherence).toHaveValue("75");
    expect(screen.getAllByText(/Not recorded yet/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(update).not.toHaveBeenCalled();
  });

  it("skips routes without patient mappings and shows a clear message", async () => {
    installResolverFetch(() =>
      json({ detail: "Route does not declare patient input mappings." }, 404)
    );
    renderProfile();

    expect(
      await screen.findByText(/None of the enabled routes declares patient input mappings/)
    ).toBeInTheDocument();
    expect(screen.queryByLabelText(/PHQ-9/)).not.toBeInTheDocument();
    // Demographics remain editable without any per-route form fallback.
    expect(screen.getByLabelText("First name")).toBeInTheDocument();
  });

  it("explains when no routes are available", async () => {
    installResolverFetch();
    renderProfile(patientApi(), { routes: [] });

    expect(
      await screen.findByText(/No prediction routes are available/)
    ).toBeInTheDocument();
  });

  it("navigates back and to a route view", async () => {
    installResolverFetch();
    const { onBack, onOpenRoute } = renderProfile();

    await screen.findByLabelText(/PHQ-9/);
    fireEvent.click(screen.getByRole("button", { name: "All patients" }));
    expect(onBack).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Survival demo" }));
    expect(onOpenRoute).toHaveBeenCalledWith("survival-demo");
  });

  it("deletes the patient after confirmation", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    installResolverFetch();
    const remove = vi.fn(async () => {});
    const selectPatient = vi.fn();
    const { onBack } = renderProfile(patientApi({ remove, selectPatient }));

    fireEvent.click(screen.getByRole("button", { name: "Delete patient" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith(maxPatient.id));
    expect(selectPatient).toHaveBeenCalledWith(null);
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("shows a not-found state for an unknown patient", async () => {
    installResolverFetch();
    renderProfile(patientApi(), { patientId: "missing-patient" });

    expect(await screen.findByText(/Patient “missing-patient” was not found/)).toBeInTheDocument();
  });
});
