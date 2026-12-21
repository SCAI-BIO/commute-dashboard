import { Plus, RefreshCw, Trash2, UserRound } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";

import type { PatientCreatePayload } from "../api";
import { usePatient } from "../context/PatientContext";
import {
  ageFromDateOfBirth,
  formatDate,
  formatTimestamp,
  patientDisplayName,
  todayIsoDate
} from "../lib/patientFormat";

const INPUT_CLASS =
  "w-full h-11 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500";

interface PatientListViewProps {
  onOpenPatient: (patientId: string) => void;
}

/** Patient list: the entry point of the patient-centric app. */
export function PatientListView({ onOpenPatient }: PatientListViewProps) {
  const patientApi = usePatient();
  const { state, isRefreshing, reload, remove, selectPatient } = patientApi;
  const [showCreate, setShowCreate] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const patients = state.status === "ready" ? state.patients : [];

  const handleDelete = async (patientId: string, name: string) => {
    if (!window.confirm(`Delete ${name}? This cannot be undone.`)) return;
    setDeletingId(patientId);
    setActionError(null);
    try {
      await remove(patientId);
      if (patientApi.selectedPatientId === patientId) {
        selectPatient(null);
      }
    } catch (error: unknown) {
      setActionError(error instanceof Error ? error.message : "Unable to delete the patient.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="max-w-5xl mx-auto py-4 space-y-5">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Patients</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Select a patient to view their profile and resolved route inputs.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={reload}
            disabled={isRefreshing}
            className="flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50 px-3 py-1.5 rounded-lg transition-colors"
          >
            <RefreshCw size={14} className={isRefreshing ? "animate-spin" : ""} />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setShowCreate((open) => !open)}
            className="flex items-center gap-1.5 bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-semibold px-4 py-2 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 transition-colors"
          >
            <Plus size={15} />
            Add New Patient
          </button>
        </div>
      </div>

      {showCreate && (
        <CreatePatientPanel
          onCancel={() => setShowCreate(false)}
          onCreated={(patientId) => {
            selectPatient(patientId);
            setShowCreate(false);
            onOpenPatient(patientId);
          }}
        />
      )}

      {actionError && (
        <p role="alert" className="text-sm text-red-600 dark:text-red-400">
          {actionError}
        </p>
      )}

      {state.status === "loading" || state.status === "idle" ? (
        <Notice>Loading patients…</Notice>
      ) : state.status === "error" ? (
        <Notice>
          <span className="font-semibold text-slate-900 dark:text-slate-100">
            Couldn't load patients.
          </span>{" "}
          {state.message}
          <button
            type="button"
            onClick={reload}
            className="mt-3 block mx-auto border border-slate-300 dark:border-slate-600 rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-700 dark:text-slate-300"
          >
            Retry
          </button>
        </Notice>
      ) : patients.length === 0 ? (
        <Notice>
          No patients yet. Use “Add New Patient” to create the first one.
        </Notice>
      ) : (
        <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200/70 dark:border-slate-700/70 shadow-sm overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs font-semibold text-slate-500 dark:text-slate-400 border-b border-slate-200/70 dark:border-slate-700/70">
                <th className="px-6 py-3">Patient</th>
                <th className="px-6 py-3">Date of birth</th>
                <th className="px-6 py-3">COVID-19 history</th>
                <th className="px-6 py-3">Last updated</th>
                <th className="px-6 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {patients.map((patient) => {
                const name = patientDisplayName(patient);
                const age = ageFromDateOfBirth(patient.clinical_data.date_of_birth);
                return (
                  <tr
                    key={patient.id}
                    className="hover:bg-slate-50 dark:hover:bg-slate-800/50 align-top"
                  >
                    <td className="px-6 py-4">
                      <div className="flex items-start gap-2">
                        <UserRound size={16} className="mt-0.5 flex-none text-slate-400 dark:text-slate-500" />
                        <div>
                          <p className="font-semibold text-slate-900 dark:text-slate-100">{name}</p>
                          <p className="text-[11px] text-slate-400 dark:text-slate-500 mt-0.5">
                            ID {patient.id.slice(0, 8)}
                          </p>
                        </div>
                      </div>
                    </td>
                    <td className="px-6 py-4 text-slate-700 dark:text-slate-300">
                      {formatDate(patient.clinical_data.date_of_birth)}
                      {age !== null && (
                        <span className="text-slate-400 dark:text-slate-500"> ({age})</span>
                      )}
                    </td>
                    <td className="px-6 py-4">
                      <span
                        className={`inline-block rounded-md text-xs font-semibold px-2 py-0.5 ${
                          patient.clinical_data.had_covid
                            ? "bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300"
                            : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                        }`}
                      >
                        {patient.clinical_data.had_covid ? "Yes" : "No"}
                      </span>
                      {patient.clinical_data.had_covid &&
                        patient.clinical_data.first_covid_date && (
                          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                            First infection:{" "}
                            {formatDate(patient.clinical_data.first_covid_date)}
                          </p>
                        )}
                    </td>
                    <td className="px-6 py-4 text-slate-700 dark:text-slate-300">
                      {formatTimestamp(patient.updated_at)}
                    </td>
                    <td className="px-6 py-4">
                      <div className="flex items-center justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            selectPatient(patient.id);
                            onOpenPatient(patient.id);
                          }}
                          className="border border-slate-300 dark:border-slate-600 text-slate-700 dark:text-slate-300 text-xs font-semibold px-3 py-1.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
                        >
                          Open profile
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDelete(patient.id, name)}
                          disabled={deletingId === patient.id}
                          aria-label={`Delete ${name}`}
                          className="flex items-center gap-1 border border-red-200 dark:border-red-900/60 text-red-700 dark:text-red-300 text-xs font-semibold px-3 py-1.5 rounded-lg hover:bg-red-50 dark:hover:bg-red-950/40 disabled:opacity-50 transition-colors"
                        >
                          <Trash2 size={13} />
                          {deletingId === patient.id ? "Deleting…" : "Delete"}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function CreatePatientPanel({
  onCreated,
  onCancel
}: {
  onCreated: (patientId: string) => void;
  onCancel: () => void;
}) {
  const { create } = usePatient();
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dateOfBirth, setDateOfBirth] = useState("");
  const [hadCovid, setHadCovid] = useState(false);
  const [firstCovidDate, setFirstCovidDate] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canSubmit =
    firstName.trim().length > 0 &&
    lastName.trim().length > 0 &&
    dateOfBirth.length > 0 &&
    !isSaving;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSubmit) return;
    const payload: PatientCreatePayload = {
      first_name: firstName.trim(),
      last_name: lastName.trim(),
      clinical_data: {
        date_of_birth: dateOfBirth,
        had_covid: hadCovid,
        first_covid_date: hadCovid && firstCovidDate ? firstCovidDate : null,
        // Clinical features are derived from routes and edited in the profile.
        clinical_features: {}
      }
    };
    setIsSaving(true);
    setError(null);
    try {
      const record = await create(payload);
      onCreated(record.id);
    } catch (createError: unknown) {
      setError(createError instanceof Error ? createError.message : "Unable to create the patient.");
      setIsSaving(false);
    }
  };

  return (
    <form
      onSubmit={(event) => void submit(event)}
      className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200/70 dark:border-slate-700/70 shadow-sm p-6 space-y-4"
    >
      <h2 className="text-base font-semibold">New patient</h2>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Field label="First name">
          <input className={INPUT_CLASS} value={firstName} onChange={(event) => setFirstName(event.target.value)} />
        </Field>
        <Field label="Last name">
          <input className={INPUT_CLASS} value={lastName} onChange={(event) => setLastName(event.target.value)} />
        </Field>
        <Field label="Date of birth">
          <input
            type="date"
            className={INPUT_CLASS}
            value={dateOfBirth}
            onChange={(event) => setDateOfBirth(event.target.value)}
          />
        </Field>
        <Field label="COVID-19 history">
          <select
            className={INPUT_CLASS}
            value={hadCovid ? "yes" : "no"}
            onChange={(event) => {
              const nextHadCovid = event.target.value === "yes";
              setHadCovid(nextHadCovid);
              if (!nextHadCovid) setFirstCovidDate("");
            }}
          >
            <option value="no">No</option>
            <option value="yes">Yes</option>
          </select>
        </Field>
        <Field label="First COVID-19 infection date">
          <input
            className={`${INPUT_CLASS} disabled:opacity-50`}
            type="date"
            max={todayIsoDate()}
            value={hadCovid ? firstCovidDate : ""}
            disabled={!hadCovid}
            onChange={(event) => setFirstCovidDate(event.target.value)}
          />
        </Field>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-600 dark:text-red-400">
          {error}
        </p>
      )}
      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={!canSubmit}
          className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-semibold px-5 py-2 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 disabled:opacity-50 transition-colors"
        >
          {isSaving ? "Creating…" : "Create patient"}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={isSaving}
          className="text-sm font-medium text-slate-500 dark:text-slate-400 hover:underline disabled:opacity-50"
        >
          Cancel
        </button>
      </div>
    </form>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
        {label}
      </span>
      {children}
    </label>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200/70 dark:border-slate-700/70 bg-white dark:bg-slate-900 px-6 py-10 text-center">
      <p className="text-sm text-slate-500 dark:text-slate-400 max-w-md mx-auto">{children}</p>
    </div>
  );
}
