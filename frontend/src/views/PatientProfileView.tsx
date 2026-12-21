import { ArrowLeft, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";

import type { PatientRecord, PatientUpdatePayload, PredictionRoute } from "../api";
import { Card } from "../components/Card";
import { FeatureField } from "../components/FeatureField";
import { usePatient } from "../context/PatientContext";
import { usePatientFeatureFields } from "../hooks/usePatientFeatureFields";
import {
  patientFeatureValue,
  type PatientFeatureField
} from "../lib/patientFeatures";
import {
  ageFromDateOfBirth,
  formatDate,
  patientDisplayName,
  todayIsoDate
} from "../lib/patientFormat";

const INPUT_CLASS =
  "w-full h-11 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500";

interface PatientProfileViewProps {
  patientId: string;
  routes: PredictionRoute[];
  onBack: () => void;
  onOpenRoute: (routeId: string) => void;
}

function numericValue(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function baselineClinicalValues(
  patient: PatientRecord,
  fields: PatientFeatureField[]
): Record<string, number> {
  const values: Record<string, number> = {};
  for (const field of fields) {
    const value = numericValue(patientFeatureValue(patient, field.canonicalId));
    if (value !== undefined) values[field.canonicalId] = value;
  }
  return values;
}

/** Patient profile: demographics plus the clinical fields routes consume. */
export function PatientProfileView({
  patientId,
  routes,
  onBack,
  onOpenRoute
}: PatientProfileViewProps) {
  const patientApi = usePatient();
  const { state, selectedPatient, selectPatient, update, remove } = patientApi;
  const patient =
    selectedPatient?.id === patientId
      ? selectedPatient
      : state.status === "ready"
        ? state.patients.find((candidate) => candidate.id === patientId) ?? null
        : null;

  const fieldsApi = usePatientFeatureFields(patient?.id ?? null, routes);
  const fields = fieldsApi.state.status === "ready" ? fieldsApi.state.fields : [];
  const sexField = fields.find((field) => field.canonicalId === "sex_at_birth");
  const clinicalFields = fields.filter((field) => field.canonicalId !== "sex_at_birth");

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dateOfBirth, setDateOfBirth] = useState("");
  const [hadCovid, setHadCovid] = useState(false);
  const [firstCovidDate, setFirstCovidDate] = useState("");
  const [clinicalDrafts, setClinicalDrafts] = useState<Record<string, number>>({});
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  // Selecting through the URL establishes the shared patient context too.
  useEffect(() => {
    if (patient && selectedPatient?.id !== patient.id) {
      selectPatient(patient.id);
    }
  }, [patient, selectedPatient?.id, selectPatient]);

  // Reset the editable form whenever the saved record changes.
  useEffect(() => {
    if (!patient) return;
    setFirstName(patient.first_name);
    setLastName(patient.last_name);
    setDateOfBirth(patient.clinical_data.date_of_birth);
    setHadCovid(patient.clinical_data.had_covid);
    setFirstCovidDate(patient.clinical_data.first_covid_date ?? "");
    setClinicalDrafts({});
  }, [patient?.id, patient?.updated_at]);

  const baseline = useMemo(
    () => (patient ? baselineClinicalValues(patient, fields) : {}),
    [patient, fields]
  );

  // Route defaults are acceptable without editing every field. Persisting them
  // on save makes the profile explicit and lets the route resolver use them.
  const defaultedClinicalValues = useMemo(() => {
    const values: Record<string, number> = {};
    for (const field of fields) {
      if (baseline[field.canonicalId] !== undefined) continue;
      const value = clinicalDrafts[field.canonicalId] ?? field.default;
      if (typeof value === "number" && Number.isFinite(value)) {
        values[field.canonicalId] = value;
      }
    }
    return values;
  }, [fields, baseline, clinicalDrafts]);

  if (state.status === "loading" || state.status === "idle") {
    return <Notice>Loading patient…</Notice>;
  }

  if (state.status === "error") {
    return (
      <Notice>
        <span className="font-semibold text-slate-900 dark:text-slate-100">
          Couldn't load the patient.
        </span>{" "}
        {state.message}
      </Notice>
    );
  }

  if (!patient) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 h-full text-center">
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Patient “{patientId}” was not found.
        </p>
        <button
          type="button"
          onClick={onBack}
          className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-medium px-4 py-2 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 transition-colors"
        >
          Back to patients
        </button>
      </div>
    );
  }

  const demographicsChanged =
    firstName !== patient.first_name ||
    lastName !== patient.last_name ||
    dateOfBirth !== patient.clinical_data.date_of_birth ||
    hadCovid !== patient.clinical_data.had_covid ||
    firstCovidDate !== (patient.clinical_data.first_covid_date ?? "");
  const defaultedFieldCount = Object.keys(defaultedClinicalValues).length;
  const editedFieldCount = Object.keys(clinicalDrafts).length;
  const clinicalChanged = editedFieldCount > 0 || defaultedFieldCount > 0;
  const demographicsValid =
    firstName.trim().length > 0 &&
    lastName.trim().length > 0 &&
    dateOfBirth.length > 0;
  const canSave = demographicsValid && (demographicsChanged || clinicalChanged) && !isSaving;

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSave) return;
    const payload: PatientUpdatePayload = {
      first_name: firstName.trim(),
      last_name: lastName.trim(),
      date_of_birth: dateOfBirth,
      had_covid: hadCovid,
      first_covid_date: hadCovid && firstCovidDate ? firstCovidDate : null
    };
    if (clinicalChanged) {
      payload.clinical_features = {
        ...defaultedClinicalValues,
        ...clinicalDrafts
      };
    }

    setIsSaving(true);
    setSaveError(null);
    setSaveMessage(null);
    try {
      await update(patient.id, payload);
      setClinicalDrafts({});
      setSaveMessage("Patient saved.");
      fieldsApi.reload();
    } catch (error: unknown) {
      setSaveError(error instanceof Error ? error.message : "Unable to save the patient.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm(`Delete ${patientDisplayName(patient)}? This cannot be undone.`)) return;
    setIsDeleting(true);
    setSaveError(null);
    try {
      await remove(patient.id);
      selectPatient(null);
      onBack();
    } catch (error: unknown) {
      setSaveError(error instanceof Error ? error.message : "Unable to delete the patient.");
      setIsDeleting(false);
    }
  };

  const age = ageFromDateOfBirth(patient.clinical_data.date_of_birth);

  const renderEditableFeature = (field: PatientFeatureField) => {
    const stored = baseline[field.canonicalId];
    const value = clinicalDrafts[field.canonicalId] ?? stored ?? field.default;
    return (
      <div key={field.canonicalId} className="flex flex-col gap-1">
        <FeatureField
          feature={{ ...field, id: field.canonicalId }}
          value={value}
          onChange={(featureId, next) =>
            setClinicalDrafts((previous) => ({ ...previous, [featureId]: next }))
          }
        />
        {stored === undefined && clinicalDrafts[field.canonicalId] === undefined && (
          <span className="text-[11px] text-slate-400 dark:text-slate-500">
            Using the route default; save to record it on the patient.
          </span>
        )}
      </div>
    );
  };

  return (
    <div className="max-w-5xl mx-auto py-4 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <button
            type="button"
            onClick={onBack}
            className="flex items-center gap-1.5 text-xs font-medium text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 mb-2"
          >
            <ArrowLeft size={14} />
            All patients
          </button>
          <h1 className="text-3xl font-bold tracking-tight">{patientDisplayName(patient)}</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            {formatDate(patient.clinical_data.date_of_birth)}
            {age !== null && ` (${age})`} · COVID-19 history:{" "}
            {patient.clinical_data.had_covid ? "Yes" : "No"}
            {patient.clinical_data.had_covid &&
              patient.clinical_data.first_covid_date && (
                <> · First infection: {formatDate(patient.clinical_data.first_covid_date)}</>
              )}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleDelete()}
          disabled={isDeleting}
          className="flex items-center gap-1.5 border border-red-200 dark:border-red-900/60 text-red-700 dark:text-red-300 text-xs font-semibold px-3 py-1.5 rounded-lg hover:bg-red-50 dark:hover:bg-red-950/40 disabled:opacity-50 transition-colors"
        >
          <Trash2 size={13} />
          {isDeleting ? "Deleting…" : "Delete patient"}
        </button>
      </div>

      <form onSubmit={(event) => void handleSave(event)} className="space-y-5">
        <Card title="Demographics">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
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
            {sexField && renderEditableFeature(sexField)}
          </div>
        </Card>

        <Card title="Clinical features">
          <p className="text-xs leading-relaxed text-slate-500 dark:text-slate-400 mb-4">
            These fields come from the patient input mappings of the enabled prediction
            routes. Values are stored once on the patient and reused by every route that
            maps to them.
          </p>

          {fieldsApi.state.status === "loading" ? (
            <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
              Loading route-declared clinical fields…
            </p>
          ) : (
            <>
              {clinicalFields.length === 0 ? (
                <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
                  {routes.length === 0
                    ? "No prediction routes are available, so no clinical fields are declared."
                    : fields.length === 0
                      ? "None of the enabled routes declares patient input mappings, so there are no additional clinical fields to edit."
                      : "All route-declared clinical fields are shown under demographics."}
                </p>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  {clinicalFields.map(renderEditableFeature)}
                </div>
              )}

              {fieldsApi.state.status === "ready" && fieldsApi.state.notConfiguredRouteIds.length > 0 && (
                <p className="text-[11px] text-slate-400 dark:text-slate-500 mt-4">
                  {fieldsApi.state.notConfiguredRouteIds.length}{" "}
                  {fieldsApi.state.notConfiguredRouteIds.length === 1 ? "route does" : "routes do"}{" "}
                  not declare patient input mappings and are excluded here.
                </p>
              )}
              {fieldsApi.state.status === "ready" &&
                fieldsApi.state.errors.map((message) => (
                  <p key={message} role="alert" className="text-xs text-red-600 dark:text-red-400 mt-3">
                    {message}
                  </p>
                ))}
            </>
          )}
        </Card>

        {saveError && (
          <p role="alert" className="text-sm text-red-600 dark:text-red-400">
            {saveError}
          </p>
        )}
        {saveMessage && (
          <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">
            {saveMessage}
          </p>
        )}

        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={!canSave}
            className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-semibold px-6 py-2.5 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 disabled:opacity-50 transition-colors"
          >
            {isSaving ? "Saving…" : "Save changes"}
          </button>
          <button
            type="button"
            onClick={onBack}
            disabled={isSaving}
            className="text-sm font-medium text-slate-500 dark:text-slate-400 hover:underline disabled:opacity-50"
          >
            Cancel
          </button>
        </div>
      </form>

      {routes.length > 0 && (
        <Card title="Route views">
          <div className="flex flex-wrap gap-2">
            {routes.map((route) => (
              <button
                key={route.id}
                type="button"
                onClick={() => onOpenRoute(route.id)}
                className="border border-slate-300 dark:border-slate-600 text-slate-700 dark:text-slate-300 text-xs font-semibold px-3 py-1.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
              >
                {route.label}
              </button>
            ))}
          </div>
        </Card>
      )}
    </div>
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
    <div className="flex items-center justify-center p-8 min-h-64">
      <p className="text-sm text-slate-500 dark:text-slate-400 text-center max-w-md">{children}</p>
    </div>
  );
}
