import { useCallback, useEffect, useRef, useState } from "react";

import {
  explainRoute,
  fetchPredictionRoutes,
  predictRoute,
  type PredictionEnvelope,
  type PredictionRoute,
  type OutputBlock
} from "../api";
import { normalizeViews } from "../lib/routeView";
import type { DiscoveryState, RouteEntries, RouteEntry } from "../types";

/** Stable key for one patient's view of a route. */
export function routeEntryKey(patientId: string, routeId: string): string {
  return `${patientId}::${routeId}`;
}

export function createRouteEntry(): RouteEntry {
  return {
    prediction: null,
    explanation: null,
    predictionStatus: "idle",
    explainStatus: "idle",
    error: null,
    explanationError: null
  };
}

function normalizeEndpoint(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/**
 * Coerce a discovery entry into the shape the UI relies on. Unknown fields are
 * preserved; missing presentation fields are given safe defaults so a slightly
 * different backend contract cannot crash the shell.
 */
function normalizeRoute(raw: unknown): PredictionRoute | null {
  if (typeof raw !== "object" || raw === null) return null;
  const candidate = raw as Record<string, unknown>;
  if (typeof candidate.id !== "string" || candidate.id.length === 0) return null;

  const id = candidate.id;
  const endpoints =
    typeof candidate.endpoints === "object" && candidate.endpoints !== null
      ? (candidate.endpoints as Record<string, unknown>)
      : {};

  return {
    ...(candidate as PredictionRoute),
    id,
    label:
      typeof candidate.label === "string" && candidate.label.length > 0
        ? candidate.label
        : id,
    views: normalizeViews(candidate.views),
    features: Array.isArray(candidate.features)
      ? (candidate.features as PredictionRoute["features"])
      : [],
    outputs: Array.isArray(candidate.outputs)
      ? (candidate.outputs as PredictionRoute["outputs"])
      : [],
    endpoints: {
      predict:
        normalizeEndpoint(endpoints.predict) ??
        `/api/prediction-routes/${encodeURIComponent(id)}/predict`,
      explain: normalizeEndpoint(endpoints.explain)
    }
  };
}

function normalizeRoutes(payload: unknown): PredictionRoute[] {
  if (typeof payload !== "object" || payload === null) return [];
  const routes = (payload as { routes?: unknown }).routes;
  if (!Array.isArray(routes)) return [];
  return routes
    .map(normalizeRoute)
    .filter((route): route is PredictionRoute => route !== null);
}

function configuredDefaultRouteId(payload: unknown): string | null {
  if (typeof payload !== "object" || payload === null) return null;
  const candidate = (payload as { default_route_id?: unknown }).default_route_id;
  return typeof candidate === "string" ? candidate : null;
}

function normalizeEnvelope(value: unknown, route: PredictionRoute): PredictionEnvelope {
  const envelope =
    typeof value === "object" && value !== null
      ? (value as Record<string, unknown>)
      : {};
  return {
    ...(envelope as PredictionEnvelope),
    route_id:
      typeof envelope.route_id === "string" ? envelope.route_id : route.id,
    features:
      typeof envelope.features === "object" && envelope.features !== null
        ? (envelope.features as Record<string, unknown>)
        : {},
    outputs: Array.isArray(envelope.outputs)
      ? envelope.outputs.filter(
          (block): block is OutputBlock =>
            typeof block === "object" &&
            block !== null &&
            typeof (block as OutputBlock).id === "string"
        )
      : []
  };
}

/** Merge explain outputs over predict outputs by output id. */
export function mergeEnvelopes(
  base: PredictionEnvelope | null,
  extra: PredictionEnvelope | null
): PredictionEnvelope | null {
  if (!base) return extra;
  if (!extra) return base;
  const byId = new Map<string, OutputBlock>();
  for (const block of base.outputs) byId.set(block.id, block);
  for (const block of extra.outputs) byId.set(block.id, block);
  return {
    ...base,
    outputs: Array.from(byId.values())
  };
}

/** The envelope the page should render for a route entry. */
export function resultEnvelope(entry: RouteEntry | undefined): PredictionEnvelope | null {
  if (!entry) return null;
  return mergeEnvelopes(entry.prediction, entry.explanation);
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

/**
 * Fetches route discovery once (per auth session) and owns prediction/explain
 * state for each (patient, route) pair. Patient inputs are not stored here:
 * they are resolved by the backend for the selected patient.
 */
export function usePredictionRoutes(enabled: boolean) {
  const [discovery, setDiscovery] = useState<DiscoveryState>(
    enabled ? { status: "loading" } : { status: "idle" }
  );
  const [entries, setEntries] = useState<RouteEntries>({});
  const [reloadKey, setReloadKey] = useState(0);

  const entriesRef = useRef(entries);
  entriesRef.current = entries;

  // Incremented whenever a patient/route's resolved inputs change or a new
  // request starts, so an in-flight response for older inputs is dropped.
  const versionsRef = useRef<Record<string, number>>({});

  useEffect(() => {
    if (!enabled) {
      setDiscovery({ status: "idle" });
      setEntries({});
      versionsRef.current = {};
      return;
    }

    let isMounted = true;
    setDiscovery({ status: "loading" });

    fetchPredictionRoutes()
      .then((payload) => {
        if (!isMounted) return;
        const routes = normalizeRoutes(payload);
        const configured = configuredDefaultRouteId(payload);
        const defaultRouteId =
          routes.find((route) => route.id === configured)?.id ??
          routes.find((route) => route.default)?.id ??
          routes[0]?.id ??
          null;

        setDiscovery({ status: "ready", routes, defaultRouteId });
      })
      .catch((error: unknown) => {
        if (!isMounted) return;
        setDiscovery({
          status: "error",
          message: errorMessage(error, "Unable to load prediction routes.")
        });
      });

    return () => {
      isMounted = false;
    };
  }, [enabled, reloadKey]);

  const retry = useCallback(() => {
    setReloadKey((key) => key + 1);
  }, []);

  /** Drop any displayed result and invalidate in-flight requests for one key. */
  const clearResult = useCallback((patientId: string, routeId: string) => {
    const key = routeEntryKey(patientId, routeId);
    versionsRef.current[key] = (versionsRef.current[key] ?? 0) + 1;
    setEntries((previous) => {
      if (!(key in previous)) return previous;
      return { ...previous, [key]: createRouteEntry() };
    });
  }, []);

  const predict = useCallback(
    async (route: PredictionRoute, patientId: string, values: Record<string, number>) => {
      const key = routeEntryKey(patientId, route.id);
      const entry = entriesRef.current[key];
      if (entry?.predictionStatus === "loading") return;

      const version = versionsRef.current[key] ?? 0;

      setEntries((previous) => ({
        ...previous,
        [key]: { ...(previous[key] ?? createRouteEntry()), predictionStatus: "loading", error: null }
      }));

      try {
        const response = normalizeEnvelope(await predictRoute(route, values), route);
        if ((versionsRef.current[key] ?? 0) !== version) return;
        setEntries((previous) => ({
          ...previous,
          [key]: {
            ...(previous[key] ?? createRouteEntry()),
            prediction: response,
            explanation: null,
            predictionStatus: "success",
            explainStatus: "idle",
            error: null,
            explanationError: null
          }
        }));
      } catch (error: unknown) {
        if ((versionsRef.current[key] ?? 0) !== version) return;
        setEntries((previous) => ({
          ...previous,
          [key]: {
            ...(previous[key] ?? createRouteEntry()),
            predictionStatus: "error",
            error: errorMessage(error, "Prediction request failed.")
          }
        }));
      }
    },
    []
  );

  const explain = useCallback(
    async (route: PredictionRoute, patientId: string, values: Record<string, number>) => {
      const key = routeEntryKey(patientId, route.id);
      const entry = entriesRef.current[key];
      if (entry?.explainStatus === "loading") return;

      const version = versionsRef.current[key] ?? 0;

      setEntries((previous) => ({
        ...previous,
        [key]: {
          ...(previous[key] ?? createRouteEntry()),
          explainStatus: "loading",
          explanationError: null
        }
      }));

      try {
        const response = normalizeEnvelope(await explainRoute(route, values), route);
        if ((versionsRef.current[key] ?? 0) !== version) return;
        setEntries((previous) => ({
          ...previous,
          [key]: {
            ...(previous[key] ?? createRouteEntry()),
            explanation: response,
            explainStatus: "success",
            explanationError: null
          }
        }));
      } catch (error: unknown) {
        if ((versionsRef.current[key] ?? 0) !== version) return;
        setEntries((previous) => ({
          ...previous,
          [key]: {
            ...(previous[key] ?? createRouteEntry()),
            explainStatus: "error",
            explanationError: errorMessage(error, "Explanation request failed.")
          }
        }));
      }
    },
    []
  );

  return {
    discovery,
    entries,
    retry,
    clearResult,
    predict,
    explain
  };
}

export type PredictionRoutesApi = ReturnType<typeof usePredictionRoutes>;
