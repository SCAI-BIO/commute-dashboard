import { useCallback, useEffect, useRef, useState } from "react";

import {
  fetchPatientRouteInputs,
  isNotFoundError,
  type PredictionRoute
} from "../api";
import {
  derivePatientFeatureFields,
  type RouteInputsEntry
} from "../lib/patientFeatures";
import type { PatientFeatureFieldsState } from "../types";

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Unable to resolve patient inputs.";
}

/**
 * Derive the patient profile's clinical field set from the enabled routes.
 *
 * Discovery exposes each route's feature schemas but not its patient mapping,
 * so the resolver's `sources` metadata is the projection of the backend
 * catalog. Routes that did not opt in (404) are skipped; there is never a
 * per-route form fallback.
 */
export function usePatientFeatureFields(
  patientId: string | null,
  routes: PredictionRoute[]
) {
  const [state, setState] = useState<PatientFeatureFieldsState>({ status: "loading" });
  const [reloadKey, setReloadKey] = useState(0);
  const requestRef = useRef(0);
  const routeKey = routes.map((route) => route.id).join("\u0000");

  useEffect(() => {
    if (!patientId) {
      setState({ status: "loading" });
      return;
    }

    const requestId = ++requestRef.current;
    let isActive = true;
    setState({ status: "loading" });

    Promise.all(
      routes.map(async (route) => {
        try {
          const inputs = await fetchPatientRouteInputs(patientId, route.id);
          return { route, inputs } as RouteInputsEntry;
        } catch (error: unknown) {
          return { route, error };
        }
      })
    )
      .then((results) => {
        if (!isActive || requestRef.current !== requestId) return;

        const entries: RouteInputsEntry[] = [];
        const notConfiguredRouteIds: string[] = [];
        const errors: string[] = [];

        for (const result of results) {
          if ("inputs" in result) {
            entries.push(result);
          } else if (isNotFoundError(result.error)) {
            notConfiguredRouteIds.push(result.route.id);
          } else {
            errors.push(`${result.route.label}: ${messageOf(result.error)}`);
          }
        }

        setState({
          status: "ready",
          fields: derivePatientFeatureFields(entries),
          notConfiguredRouteIds,
          errors
        });
      })
      .catch((error: unknown) => {
        if (!isActive || requestRef.current !== requestId) return;
        setState({ status: "ready", fields: [], notConfiguredRouteIds: [], errors: [messageOf(error)] });
      });

    return () => {
      isActive = false;
    };
    // routeKey stands in for the route list; it changes when discovery changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patientId, routeKey, reloadKey]);

  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  return { state, reload };
}

export type PatientFeatureFieldsApi = ReturnType<typeof usePatientFeatureFields>;
