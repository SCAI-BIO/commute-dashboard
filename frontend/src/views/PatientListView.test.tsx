import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PatientProvider, type PatientApi } from "../context/PatientContext";
import { erikaPatient, maxPatient } from "../test/fixtures";
import { PatientListView } from "./PatientListView";

function patientApi(overrides: Partial<PatientApi> = {}): PatientApi {
  return {
    state: { status: "ready", patients: [maxPatient, erikaPatient] },
    isRefreshing: false,
    reload: vi.fn(),
    selectedPatientId: null,
    selectedPatient: null,
    selectPatient: vi.fn(),
    create: vi.fn(async () => maxPatient),
    update: vi.fn(async () => maxPatient),
    remove: vi.fn(async () => {}),
    ...overrides
  };
}

function renderList(api: PatientApi = patientApi()) {
  const onOpenPatient = vi.fn();
  render(
    <PatientProvider value={api}>
      <PatientListView onOpenPatient={onOpenPatient} />
    </PatientProvider>
  );
  return { api, onOpenPatient };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("PatientListView", () => {
  it("shows loading and error states with a retry", () => {
    const reload = vi.fn();
    const { unmount } = render(
      <PatientProvider value={patientApi({ state: { status: "loading" }, reload })}>
        <PatientListView onOpenPatient={vi.fn()} />
      </PatientProvider>
    );
    expect(screen.getByText("Loading patients…")).toBeInTheDocument();
    unmount();

    renderList(
      patientApi({ state: { status: "error", message: "backend down" }, reload })
    );
    expect(screen.getByText(/Couldn't load patients/)).toBeInTheDocument();
    expect(screen.getByText(/backend down/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("shows an empty state", () => {
    renderList(patientApi({ state: { status: "ready", patients: [] } }));
    expect(screen.getByText(/No patients yet/)).toBeInTheDocument();
  });

  it("lists patients and opens a profile, establishing the selection", () => {
    const selectPatient = vi.fn();
    const { onOpenPatient } = renderList(patientApi({ selectPatient }));

    const row = screen.getByRole("row", { name: /Max Mustermann/ });
    expect(within(row).getByText(/1985/)).toBeInTheDocument();
    expect(within(row).getByText("Yes")).toBeInTheDocument();
    expect(within(row).getByText(/First infection/)).toBeInTheDocument();
    fireEvent.click(within(row).getByRole("button", { name: "Open profile" }));

    expect(selectPatient).toHaveBeenCalledWith(maxPatient.id);
    expect(onOpenPatient).toHaveBeenCalledWith(maxPatient.id);
  });

  it("deletes a patient after confirmation and clears a matching selection", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const remove = vi.fn(async () => {});
    const selectPatient = vi.fn();
    renderList(
      patientApi({
        remove,
        selectPatient,
        selectedPatientId: maxPatient.id,
        selectedPatient: maxPatient
      })
    );

    fireEvent.click(screen.getByRole("button", { name: "Delete Max Mustermann" }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith(maxPatient.id));
    expect(selectPatient).toHaveBeenCalledWith(null);
  });

  it("does not delete when the confirmation is declined", () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const remove = vi.fn(async () => {});
    renderList(patientApi({ remove }));

    fireEvent.click(screen.getByRole("button", { name: "Delete Max Mustermann" }));
    expect(remove).not.toHaveBeenCalled();
  });

  it("creates a patient with demographics only", async () => {
    const created = { ...maxPatient, id: "patient-new", first_name: "New", last_name: "Patient" };
    const create = vi.fn(async () => created);
    const selectPatient = vi.fn();
    const { onOpenPatient } = renderList(patientApi({ create, selectPatient }));

    fireEvent.click(screen.getByRole("button", { name: "Add New Patient" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: " New " } });
    fireEvent.change(screen.getByLabelText("Last name"), { target: { value: "Patient" } });
    fireEvent.change(screen.getByLabelText("Date of birth"), { target: { value: "1980-01-02" } });
    fireEvent.change(screen.getByLabelText("COVID-19 history"), { target: { value: "yes" } });
    fireEvent.change(screen.getByLabelText("First COVID-19 infection date"), {
      target: { value: "2022-03-14" }
    });
    fireEvent.click(screen.getByRole("button", { name: "Create patient" }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({
      first_name: "New",
      last_name: "Patient",
      clinical_data: {
        date_of_birth: "1980-01-02",
        had_covid: true,
        first_covid_date: "2022-03-14",
        clinical_features: {}
      }
    });
    expect(selectPatient).toHaveBeenCalledWith("patient-new");
    expect(onOpenPatient).toHaveBeenCalledWith("patient-new");
  });

  it("keeps Create disabled until the required demographics are present", () => {
    renderList();
    fireEvent.click(screen.getByRole("button", { name: "Add New Patient" }));
    expect(screen.getByRole("button", { name: "Create patient" })).toBeDisabled();
    expect(screen.getByLabelText("First COVID-19 infection date")).toBeDisabled();
  });
});
