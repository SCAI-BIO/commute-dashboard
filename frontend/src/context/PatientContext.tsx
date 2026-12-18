import { createContext, useContext } from "react";

import type {
  PatientCreatePayload,
  PatientRecord,
  PatientUpdatePayload
} from "../api";
import type { PatientsState } from "../hooks/usePatients";

/**
 * Shared patient state. The selected patient is the single source of truth for
 * every route view: route inputs are resolved from this record by the backend.
 */
export interface PatientApi {
  state: PatientsState;
  isRefreshing: boolean;
  reload: () => void;
  selectedPatientId: string | null;
  selectedPatient: PatientRecord | null;
  selectPatient: (patientId: string | null) => void;
  create: (payload: PatientCreatePayload) => Promise<PatientRecord>;
  update: (patientId: string, payload: PatientUpdatePayload) => Promise<PatientRecord>;
  remove: (patientId: string) => Promise<void>;
}

const PatientContext = createContext<PatientApi | null>(null);

export const PatientProvider = PatientContext.Provider;

export function usePatient(): PatientApi {
  const context = useContext(PatientContext);
  if (!context) {
    throw new Error("usePatient must be used within a PatientProvider");
  }
  return context;
}
