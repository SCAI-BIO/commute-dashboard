import { useCallback, useEffect, useRef, useState } from "react";

import {
  fetchPatientRouteInputs,
  isNotFoundError,
  type PatientRouteInputs
} from "../api";
import type { PatientRouteInputsState } from "../types";

function messageOf(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

/**
 * Fetch one patient's resolved inputs for one discovered route. A 404 means the
 * route did not opt into patient inputs; that is a distinct, non-retryable
 * state so route views never fall back to a per-route form.
 */
export function usePatientRouteInputs(
  patientId: string | null,
  routeId: string | null
) {
  const [state, setState] = useState<PatientRouteInputsState>({ status: "idle" });
  const [reloadKey, setReloadKey] = useState(0);
  const requestRef = useRef(0);

  useEffect(() => {
    if (!patientId || !routeId) {
      setState({ status: "idle" });
      return;
    }

    const requestId = ++requestRef.current;
    let isActive = true;
    setState({ status: "loading" });

    fetchPatientRouteInputs(patientId, routeId)
      .then((inputs: PatientRouteInputs) => {
        if (!isActive || requestRef.current !== requestId) return;
        if (inputs.patient_id !== patientId || inputs.route_id !== routeId) {
          setState({
            status: "error",
            message: "The backend returned inputs for a different patient or route."
          });
          return;
        }
        setState({ status: "ready", inputs });
      })
      .catch((error: unknown) => {
        if (!isActive || requestRef.current !== requestId) return;
        if (isNotFoundError(error)) {
          setState({ status: "not-configured", message: messageOf(error, "Route inputs unavailable.") });
          return;
        }
        setState({ status: "error", message: messageOf(error, "Unable to resolve patient inputs.") });
      });

    return () => {
      isActive = false;
    };
  }, [patientId, routeId, reloadKey]);

  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  return { state, reload };
}

export type PatientRouteInputsApi = ReturnType<typeof usePatientRouteInputs>;
