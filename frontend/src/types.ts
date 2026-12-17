import type { PredictionEnvelope, PredictionRoute } from "./api";

/** Lifecycle of the one-time prediction-route discovery request. */
export type DiscoveryState =
  | { status: "idle" | "loading" }
  | { status: "ready"; routes: PredictionRoute[]; defaultRouteId: string | null }
  | { status: "error"; message: string };

/** Lifecycle of a single predict/explain request. */
export type RequestStatus = "idle" | "loading" | "success" | "error";

/**
 * All in-memory state owned by one discovered route. Entries are keyed by
 * route id so switching routes never leaks inputs or results between pages.
 */
export type RouteEntry = {
  values: Record<string, number>;
  prediction: PredictionEnvelope | null;
  explanation: PredictionEnvelope | null;
  predictionStatus: RequestStatus;
  explainStatus: RequestStatus;
  error: string | null;
  explanationError: string | null;
};

export type RouteEntries = Record<string, RouteEntry>;
