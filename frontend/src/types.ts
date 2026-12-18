import type { PredictionEnvelope, PredictionRoute } from "./api";

/** Lifecycle of the one-time prediction-route discovery request. */
export type DiscoveryState =
  | { status: "idle" | "loading" }
  | { status: "ready"; routes: PredictionRoute[]; defaultRouteId: string | null }
  | { status: "error"; message: string };

/** Lifecycle of a single predict/explain request. */
export type RequestStatus = "idle" | "loading" | "success" | "error";

/**
 * In-memory prediction/explain state for one (patient, route) pair. Input
 * values belong to the patient, not the route, so they are not stored here.
 */
export type RouteEntry = {
  prediction: PredictionEnvelope | null;
  explanation: PredictionEnvelope | null;
  predictionStatus: RequestStatus;
  explainStatus: RequestStatus;
  error: string | null;
  explanationError: string | null;
};

export type RouteEntries = Record<string, RouteEntry>;

/** Lifecycle of one route's resolved patient inputs. */
export type PatientRouteInputsState =
  | { status: "idle" | "loading" }
  | { status: "ready"; inputs: import("./api").PatientRouteInputs }
  | { status: "not-configured"; message: string }
  | { status: "error"; message: string };

/** Lifecycle of the patient-profile feature set derived from route mappings. */
export type PatientFeatureFieldsState =
  | { status: "loading" }
  | {
      status: "ready";
      fields: import("./lib/patientFeatures").PatientFeatureField[];
      /** Enabled routes that do not declare patient input mappings. */
      notConfiguredRouteIds: string[];
      /** Non-404 resolver failures; demographics can still be edited. */
      errors: string[];
    };
