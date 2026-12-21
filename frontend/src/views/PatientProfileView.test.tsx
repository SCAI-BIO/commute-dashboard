import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PredictionRoute } from "../api";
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
    expect(screen.getByLabelText("COVID-19 history")).toHaveValue("yes");
    expect(screen.getByLabelText("First COVID-19 infection date")).toHaveValue(
      "2022-03-14"
    );
    expect(screen.queryByLabelText("Diagnosis")).not.toBeInTheDocument();

    expect(await screen.findByLabelText(/PHQ-9/)).toBeInTheDocument();
    expect(screen.getByLabelText("Adherence")).toBeInTheDocument();
    expect(screen.getByLabelText(/Dose/)).toBeInTheDocument();
    expect(screen.getByLabelText("Group")).toBeInTheDocument();
    // Derived age is shown for the route, never stored as an editable feature.
    expect(screen.queryByLabelText(/Age/)).not.toBeInTheDocument();

    expect(screen.queryByText(/treatment plan/i)).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.every((call) => !String(call[0]).includes("treatment-plans"))).toBe(true);
  });

  it("disables and clears the first infection date when COVID-19 history is no", async () => {
    installResolverFetch();
    const update = vi.fn(async () => ({
      ...maxPatient,
      clinical_data: {
        ...maxPatient.clinical_data,
        had_covid: false,
        first_covid_date: null
      }
    }));
    renderProfile(patientApi({ update }));

    const firstCovidDate = screen.getByLabelText("First COVID-19 infection date");
    expect(firstCovidDate).toBeEnabled();
    expect(firstCovidDate).toHaveValue("2022-03-14");

    fireEvent.change(screen.getByLabelText("COVID-19 history"), {
      target: { value: "no" }
    });
    expect(firstCovidDate).toBeDisabled();
    expect(firstCovidDate).toHaveValue("");

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update).toHaveBeenCalledWith(
      maxPatient.id,
      expect.objectContaining({
        had_covid: false,
        first_covid_date: null
      })
    );
  });

  it("moves biological sex into demographics and removes the diagnosis field", async () => {
    const routeWithSex: PredictionRoute = {
      ...riskRoute,
      features: [
        ...riskRoute.features,
        {
          id: "sex_at_birth",
          label: "Sex at birth",
          dtype: "categorical",
          default: 0,
          category: "demographics",
          options: [
            { value: 0, label: "Male" },
            { value: 1, label: "Female" },
            { value: 2, label: "Other" }
          ]
        }
      ]
    };
    installResolverFetch(() =>
      json(
        makeRouteInputs("risk-demo", maxPatient.id, { sex_at_birth: 1, phq9: 18 }, {
          sources: {
            sex_at_birth: { kind: "patient_feature", id: "sex_at_birth" },
            phq9: { kind: "patient_feature", id: "phq9" }
          }
        })
      )
    );

    renderProfile(patientApi(), { routes: [routeWithSex] });

    const sex = await screen.findByLabelText("Sex at birth");
    const demographics = screen.getByText("Demographics").closest("article");
    const clinical = screen.getByText("Clinical features").closest("article");
    expect(demographics).toContainElement(sex);
    expect(clinical).not.toContainElement(sex);
    expect(screen.queryByLabelText("Diagnosis")).not.toBeInTheDocument();
  });

  it("saves demographics and persists route defaults only where no value is stored", async () => {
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
      had_covid: true,
      first_covid_date: "2022-03-14",
      clinical_features: { adherence: 75, dose: 100, group: 0, phq9: 20 }
    });
    expect(await screen.findByText("Patient saved.")).toBeInTheDocument();
  });

  it("accepts untouched route defaults without requiring a field edit", async () => {
    installResolverFetch();
    const update = vi.fn(async () => maxPatient);
    renderProfile(patientApi({ update }));

    const adherence = await screen.findByLabelText("Adherence");
    expect(adherence).toHaveValue("75");
    expect(screen.getAllByText(/Using the route default/).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(update).toHaveBeenCalledWith(maxPatient.id, {
      first_name: "Max",
      last_name: "Mustermann",
      date_of_birth: "1985-12-10",
      had_covid: true,
      first_covid_date: "2022-03-14",
      clinical_features: { adherence: 75, dose: 100, group: 0 }
    });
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
