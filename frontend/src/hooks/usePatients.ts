import { useCallback, useEffect, useState } from "react";

import {
  createPatient,
  deletePatient,
  fetchPatients,
  updatePatient,
  type PatientCreatePayload,
  type PatientRecord,
  type PatientUpdatePayload
} from "../api";

export type PatientsState =
  | { status: "idle" | "loading" }
  | { status: "ready"; patients: PatientRecord[] }
  | { status: "error"; message: string };

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

/**
 * Loads the current clinician's patients and exposes CRUD actions. This is
 * server state: the selected patient lives in PatientContext, not here.
 *
 * Only enable this once auth has been resolved so the request carries the
 * Basic-auth header.
 */
export function usePatients(enabled: boolean) {
  const [state, setState] = useState<PatientsState>(
    enabled ? { status: "loading" } : { status: "idle" }
  );
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!enabled) {
      setState({ status: "idle" });
      return;
    }

    let isActive = true;
    setIsRefreshing(true);
    setState((previous) =>
      previous.status === "ready" ? previous : { status: "loading" }
    );

    fetchPatients()
      .then((patients) => {
        if (isActive) setState({ status: "ready", patients });
      })
      .catch((error: unknown) => {
        if (isActive) {
          setState({
            status: "error",
            message: errorMessage(error, "Unable to load patients.")
          });
        }
      })
      .finally(() => {
        if (isActive) setIsRefreshing(false);
      });

    return () => {
      isActive = false;
    };
  }, [enabled, reloadKey]);

  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  const create = useCallback(async (payload: PatientCreatePayload): Promise<PatientRecord> => {
    const record = await createPatient(payload);
    setState((previous) =>
      previous.status === "ready"
        ? { status: "ready", patients: [...previous.patients, record] }
        : previous
    );
    return record;
  }, []);

  const update = useCallback(
    async (patientId: string, payload: PatientUpdatePayload): Promise<PatientRecord> => {
      const record = await updatePatient(patientId, payload);
      setState((previous) =>
        previous.status === "ready"
          ? {
              status: "ready",
              patients: previous.patients.map((patient) =>
                patient.id === record.id ? record : patient
              )
            }
          : previous
      );
      return record;
    },
    []
  );

  const remove = useCallback(async (patientId: string): Promise<void> => {
    await deletePatient(patientId);
    setState((previous) =>
      previous.status === "ready"
        ? {
            status: "ready",
            patients: previous.patients.filter((patient) => patient.id !== patientId)
          }
        : previous
    );
  }, []);

  return { state, isRefreshing, reload, create, update, remove };
}

export type PatientsApi = ReturnType<typeof usePatients>;
