export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? ""
).replace(/\/$/, "");

let basicAuthHeader: string | null = null;

/** Presentation hint supplied by a prediction route for a feature input. */
export type FeatureWidget = "slider" | "number" | "select";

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
  category?: string;
  min?: number;
  max?: number;
  step?: number;
  options?: FeatureOption[];
  /** Optional presentation hints; missing hints fall back to dtype defaults. */
  widget?: FeatureWidget;
  unit?: string;
  help?: string;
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

async function buildError(response: Response): Promise<Error> {
  let detail: string | undefined;
  try {
    const body = (await response.json()) as { detail?: string };
    detail = body.detail;
  } catch {
    detail = undefined;
  }

  if (response.status === 503 && detail) {
    return new Error(detail);
  }

  return new Error(
    detail
      ? `Backend API error (${response.status}): ${detail}`
      : `Backend API request failed with status ${response.status}`
  );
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
