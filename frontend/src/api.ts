export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? ""
).replace(/\/$/, "");

let basicAuthHeader: string | null = null;

/** Presentation hint supplied by a prediction route for a feature input. */
export type FeatureWidget = "slider" | "number" | "select";

/** Presentation modes a prediction route may offer. */
export type RouteView = "medical" | "patient";

/** Optional direction-specific plain-language text stored on a route feature. */
export type PatientGuidance = {
  negative_contribution?: string | null;
  positive_contribution?: string | null;
};

/** Optional route-owned plain-language content for the patient view. */
export type PatientViewContent = {
  introduction: string;
  result_explanation: string;
};

export type FeatureOption = {
  label: string;
  /** Categorical codes are numeric in the current backend contract. */
  value: number;
};

/**
 * A route-specific feature specification from discovery. `category` is an open
 * string so routes can introduce new groups without a frontend release.
 */
export type FeatureSchema = {
  id: string;
  label: string;
  dtype: "numeric" | "categorical";
  default: number;
  required?: boolean;
  category?: string;
  min?: number;
  max?: number;
  step?: number;
  options?: FeatureOption[];
  /** Optional presentation hints; missing hints fall back to dtype defaults. */
  widget?: FeatureWidget;
  unit?: string;
  help?: string;
  patient_guidance?: PatientGuidance | null;
};

/** A patient record from `GET /api/patients`. */
export type PatientClinicalData = {
  date_of_birth: string; // "YYYY-MM-DD"
  had_covid: boolean;
  first_covid_date: string | null; // "YYYY-MM-DD"
  clinical_features: Record<string, unknown>;
  genetics: Record<string, unknown>;
  proteomics: Record<string, unknown>;
};

export type PatientRecord = {
  id: string;
  clinician_id: string;
  first_name: string;
  last_name: string;
  clinical_data: PatientClinicalData;
  created_at: string;
  updated_at: string;
};

export type PatientCreatePayload = {
  first_name: string;
  last_name: string;
  clinical_data: {
    date_of_birth: string;
    had_covid: boolean;
    first_covid_date?: string | null;
    clinical_features?: Record<string, unknown>;
    genetics?: Record<string, unknown>;
    proteomics?: Record<string, unknown>;
  };
};

/** Partial update; `clinical_features` is merged by the backend. */
export type PatientUpdatePayload = {
  first_name?: string;
  last_name?: string;
  date_of_birth?: string;
  had_covid?: boolean;
  first_covid_date?: string | null;
  clinical_features?: Record<string, unknown>;
};

/** Where one route feature comes from in the canonical patient record. */
export type PatientInputSource = {
  kind: "patient_feature" | "derived" | "default" | "route_default" | "provider_resolver";
  id?: string;
  from?: string;
  transform?: string;
  value?: unknown;
  /** True when a route default filled an unrecorded patient value. */
  default_applied?: boolean;
};

export type MissingPatientInput = {
  feature_id: string;
  label: string;
  required: boolean;
};

/** Response from `GET /api/patients/{patient_id}/routes/{route_id}/inputs`. */
export type PatientRouteInputs = {
  route_id: string;
  patient_id: string;
  values: Record<string, unknown>;
  missing: MissingPatientInput[];
  sources: Record<string, PatientInputSource>;
};

/** The closed v1 output-type registry, plus room for unknown future types. */
export type OutputType =
  | "classification"
  | "regression"
  | "score"
  | "shap"
  | "text_explanation"
  | "embedding"
  | "anomaly"
  | "table"
  | "cif_curve"
  | "counterfactual_cif_curve"
  | "ite"
  | "json";

export type OutputDescriptor = {
  type: OutputType | string;
  id: string;
  label: string;
  required: boolean;
};

export type PredictionRouteEndpoints = {
  predict: string;
  explain?: string | null;
};

/** One enabled route returned by `GET /api/prediction-routes`. */
export type PredictionRoute = {
  id: string;
  label: string;
  description?: string;
  /** Configured view modes; absent discovery responses default to medical. */
  views?: RouteView[];
  /** Route-owned patient-view introduction and result explanation. */
  patient_view?: PatientViewContent | null;
  features: FeatureSchema[];
  outputs: OutputDescriptor[];
  endpoints: PredictionRouteEndpoints;
  default?: boolean;
  supports_explain?: boolean;
  schema_version?: string;
  order?: number;
  [key: string]: unknown;
};

export type PredictionRoutesResponse = {
  schema_version?: string;
  default_route_id?: string | null;
  routes: PredictionRoute[];
};

/** One standardized block inside a prediction envelope. */
export type OutputBlock = {
  type: OutputType | string;
  id: string;
  label: string;
  value: unknown;
  metadata?: Record<string, unknown>;
};

/** Versioned prediction/explain response envelope. */
export type PredictionEnvelope = {
  schema_version?: string;
  route_id: string;
  features: Record<string, unknown>;
  outputs: OutputBlock[];
  model?: Record<string, unknown>;
  disclaimer?: string;
  warnings?: string[];
};

export type AuthStatusResponse = {
  auth_enabled: boolean;
};

export type VersionResponse = {
  version: string;
};

export function fetchPredictionRoutes(): Promise<PredictionRoutesResponse> {
  return requestJson<PredictionRoutesResponse>("/api/prediction-routes");
}

/** Patient CRUD. Treatment plans are deliberately absent from this client. */
export function fetchPatients(): Promise<PatientRecord[]> {
  return requestJson<PatientRecord[]>("/api/patients");
}

export function fetchPatient(patientId: string): Promise<PatientRecord> {
  return requestJson<PatientRecord>(`/api/patients/${encodeURIComponent(patientId)}`);
}

export function createPatient(payload: PatientCreatePayload): Promise<PatientRecord> {
  return requestJson<PatientRecord>("/api/patients", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
}

export function updatePatient(
  patientId: string,
  payload: PatientUpdatePayload
): Promise<PatientRecord> {
  return requestJson<PatientRecord>(`/api/patients/${encodeURIComponent(patientId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
}

export function deletePatient(patientId: string): Promise<void> {
  return requestNoContent(`/api/patients/${encodeURIComponent(patientId)}`, {
    method: "DELETE"
  });
}

/**
 * Resolve one route's model-facing inputs from the selected patient. This is a
 * read-only backend resolver: the browser never maps patient fields itself.
 */
export function fetchPatientRouteInputs(
  patientId: string,
  routeId: string
): Promise<PatientRouteInputs> {
  return requestJson<PatientRouteInputs>(
    `/api/patients/${encodeURIComponent(patientId)}/routes/${encodeURIComponent(routeId)}/inputs`
  );
}

export function predictRoute(
  route: PredictionRoute,
  features: Record<string, number>
): Promise<PredictionEnvelope> {
  const endpoint = route.endpoints?.predict;
  if (!endpoint) {
    return Promise.reject(new Error(`Prediction route "${route.id}" has no predict endpoint.`));
  }
  return requestJson<PredictionEnvelope>(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ features })
  });
}

export function explainRoute(
  route: PredictionRoute,
  features: Record<string, number>
): Promise<PredictionEnvelope> {
  const endpoint = route.endpoints?.explain;
  if (!endpoint) {
    return Promise.reject(new Error(`Prediction route "${route.id}" does not support explanations.`));
  }
  return requestJson<PredictionEnvelope>(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ features })
  });
}

function getAuthHeaders(init?: RequestInit): Headers {
  const headers = new Headers(init?.headers);
  if (basicAuthHeader && !headers.has("Authorization")) {
    headers.set("Authorization", basicAuthHeader);
  }
  return headers;
}

/** Backend error carrying the HTTP status, so callers can branch on 404. */
export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function buildError(response: Response): Promise<ApiError> {
  let detail: string | undefined;
  try {
    const body = (await response.json()) as { detail?: string };
    detail = body.detail;
  } catch {
    detail = undefined;
  }

  if (response.status === 503 && detail) {
    return new ApiError(detail, response.status);
  }

  return new ApiError(
    detail
      ? `Backend API error (${response.status}): ${detail}`
      : `Backend API request failed with status ${response.status}`,
    response.status
  );
}

export function isNotFoundError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: getAuthHeaders(init)
  });
  if (!response.ok) {
    throw await buildError(response);
  }
  return response.json() as Promise<T>;
}

async function requestNoContent(path: string, init?: RequestInit): Promise<void> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: getAuthHeaders(init)
  });
  if (!response.ok) {
    throw await buildError(response);
  }
}

export function buildBasicAuthHeader(username: string, password: string): string {
  return `Basic ${btoa(`${username}:${password}`)}`;
}

export function setBasicAuthHeader(header: string | null): void {
  basicAuthHeader = header;
}

export function fetchAuthStatus(): Promise<AuthStatusResponse> {
  return requestJson<AuthStatusResponse>("/api/auth/status");
}

export function fetchVersion(): Promise<VersionResponse> {
  return requestJson<VersionResponse>("/api/version");
}

export function verifyBasicAuth(header: string): Promise<void> {
  return requestNoContent("/api/auth/login", {
    method: "POST",
    headers: { Authorization: header }
  });
}
