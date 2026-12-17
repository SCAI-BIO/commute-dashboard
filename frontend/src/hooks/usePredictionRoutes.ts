import { useCallback, useEffect, useRef, useState } from "react";

import {
  explainRoute,
  fetchPredictionRoutes,
  predictRoute,
  type PredictionEnvelope,
  type PredictionRoute,
  type OutputBlock
} from "../api";
import type { DiscoveryState, RouteEntries, RouteEntry } from "../types";

function toNumericDefault(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** Seed a route's form from its declared feature defaults. */
export function featureDefaults(route: PredictionRoute): Record<string, number> {
  const values: Record<string, number> = {};
  for (const feature of route.features ?? []) {
    values[feature.id] = toNumericDefault(feature.default);
  }
  return values;
}

export function createRouteEntry(route: PredictionRoute): RouteEntry {
  return {
    values: featureDefaults(route),
    prediction: null,
    explanation: null,
    predictionStatus: "idle",
    explainStatus: "idle",
    error: null,
    explanationError: null
  };
}

/**
 * Keep state isolated per route while still tolerating a discovery refresh that
 * adds/removes features: known values survive, new features pick up defaults.
 */
function syncValues(
  route: PredictionRoute,
  previous: Record<string, number>
): Record<string, number> {
  const values = featureDefaults(route);
  for (const feature of route.features ?? []) {
    if (Object.prototype.hasOwnProperty.call(previous, feature.id)) {
      values[feature.id] = previous[feature.id];
    }
  }
  return values;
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
 * Fetches route discovery once (per auth session) and owns all per-route form,
 * predict, and explain state in memory.
 */
export function usePredictionRoutes(enabled: boolean) {
  const [discovery, setDiscovery] = useState<DiscoveryState>(
    enabled ? { status: "loading" } : { status: "idle" }
  );
  const [entries, setEntries] = useState<RouteEntries>({});
  const [reloadKey, setReloadKey] = useState(0);

  const entriesRef = useRef(entries);
  entriesRef.current = entries;

  // Incremented whenever a route's inputs change, so an in-flight response for
  // older values can never overwrite the page.
  const versionsRef = useRef<Record<string, number>>({});

  useEffect(() => {
    if (!enabled) {
      setDiscovery({ status: "idle" });
      setEntries({});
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
        setEntries((previous) => {
          const next: RouteEntries = {};
          for (const route of routes) {
            const existing = previous[route.id];
            next[route.id] = existing
              ? { ...existing, values: syncValues(route, existing.values) }
              : createRouteEntry(route);
          }
          return next;
        });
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

  const updateValue = useCallback(
    (routeId: string, featureId: string, value: number) => {
      versionsRef.current[routeId] = (versionsRef.current[routeId] ?? 0) + 1;
      setEntries((previous) => {
        const entry = previous[routeId];
        if (!entry) return previous;
        return {
          ...previous,
          [routeId]: {
            ...entry,
            values: { ...entry.values, [featureId]: value },
            // An input edit invalidates any previously displayed result.
            prediction: null,
            explanation: null,
            predictionStatus: "idle",
            explainStatus: "idle",
            error: null,
            explanationError: null
          }
        };
      });
    },
    []
  );

  const resetValues = useCallback((route: PredictionRoute) => {
    versionsRef.current[route.id] = (versionsRef.current[route.id] ?? 0) + 1;
    setEntries((previous) => {
      const entry = previous[route.id];
      if (!entry) return previous;
      return {
        ...previous,
        [route.id]: {
          ...entry,
          values: featureDefaults(route),
          prediction: null,
          explanation: null,
          predictionStatus: "idle",
          explainStatus: "idle",
          error: null,
          explanationError: null
        }
      };
    });
  }, []);

  const predict = useCallback(async (route: PredictionRoute) => {
    const entry = entriesRef.current[route.id];
    if (!entry || entry.predictionStatus === "loading") return;

    const values = { ...entry.values };
    const version = versionsRef.current[route.id] ?? 0;

    setEntries((previous) => {
      const current = previous[route.id];
      if (!current) return previous;
      return {
        ...previous,
        [route.id]: { ...current, predictionStatus: "loading", error: null }
      };
    });

    try {
      const response = normalizeEnvelope(await predictRoute(route, values), route);
      if ((versionsRef.current[route.id] ?? 0) !== version) {
        // Inputs changed while the request was in flight; drop the stale result.
        setEntries((previous) => {
          const current = previous[route.id];
          if (!current) return previous;
          return {
            ...previous,
            [route.id]: { ...current, predictionStatus: "idle" }
          };
        });
        return;
      }
      setEntries((previous) => {
        const current = previous[route.id];
        if (!current) return previous;
        return {
          ...previous,
          [route.id]: {
            ...current,
            prediction: response,
            explanation: null,
            predictionStatus: "success",
            explainStatus: "idle",
            error: null,
            explanationError: null
          }
        };
      });
    } catch (error: unknown) {
      if ((versionsRef.current[route.id] ?? 0) !== version) return;
      setEntries((previous) => {
        const current = previous[route.id];
        if (!current) return previous;
        return {
          ...previous,
          [route.id]: {
            ...current,
            predictionStatus: "error",
            error: errorMessage(error, "Prediction request failed.")
          }
        };
      });
    }
  }, []);

  const explain = useCallback(async (route: PredictionRoute) => {
    const entry = entriesRef.current[route.id];
    if (!entry || entry.explainStatus === "loading") return;

    const values = { ...entry.values };
    const version = versionsRef.current[route.id] ?? 0;

    setEntries((previous) => {
      const current = previous[route.id];
      if (!current) return previous;
      return {
        ...previous,
        [route.id]: { ...current, explainStatus: "loading", explanationError: null }
      };
    });

    try {
      const response = normalizeEnvelope(await explainRoute(route, values), route);
      if ((versionsRef.current[route.id] ?? 0) !== version) {
        setEntries((previous) => {
          const current = previous[route.id];
          if (!current) return previous;
          return {
            ...previous,
            [route.id]: { ...current, explainStatus: "idle" }
          };
        });
        return;
      }
      setEntries((previous) => {
        const current = previous[route.id];
        if (!current) return previous;
        return {
          ...previous,
          [route.id]: {
            ...current,
            explanation: response,
            explainStatus: "success",
            explanationError: null
          }
        };
      });
    } catch (error: unknown) {
      if ((versionsRef.current[route.id] ?? 0) !== version) return;
      setEntries((previous) => {
        const current = previous[route.id];
        if (!current) return previous;
        return {
          ...previous,
          [route.id]: {
            ...current,
            explainStatus: "error",
            explanationError: errorMessage(error, "Explanation request failed.")
          }
        };
      });
    }
  }, []);

  return {
    discovery,
    entries,
    retry,
    updateValue,
    resetValues,
    predict,
    explain
  };
}

export type PredictionRoutesApi = ReturnType<typeof usePredictionRoutes>;
