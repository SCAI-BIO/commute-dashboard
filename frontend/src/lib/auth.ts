import type { RouteView } from "../api";
import {
  AUTH_HEADER_STORAGE_KEY,
  LEGACY_RESULT_ROUTE_IDS,
  PATIENTS_PATH_PREFIX,
  RESULTS_PATH_PREFIX,
  SELECTED_PATIENT_STORAGE_KEY
} from "../constants";

export function getStoredAuthHeader(): string | null {
  return sessionStorage.getItem(AUTH_HEADER_STORAGE_KEY);
}

export function persistAuthHeader(header: string): void {
  sessionStorage.setItem(AUTH_HEADER_STORAGE_KEY, header);
}

export function clearAuthHeader(): void {
  sessionStorage.removeItem(AUTH_HEADER_STORAGE_KEY);
}

/** Build the canonical URL for a discovered route page. */
export function resultPath(routeId: string): string {
  return `${RESULTS_PATH_PREFIX}/${encodeURIComponent(routeId)}`;
}

/** Extract the `{route_id}` segment of `/results/{route_id}`, if present. */
export function parseResultRouteId(pathname: string): string | null {
  const match = new RegExp(`^${RESULTS_PATH_PREFIX}/([^/]+)/?$`).exec(pathname);
  if (!match) return null;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

/** Legacy role-based result paths (`/results/patient` etc.). */
export function isLegacyResultPath(pathname: string): boolean {
  const routeId = parseResultRouteId(pathname);
  return routeId !== null && (LEGACY_RESULT_ROUTE_IDS as readonly string[]).includes(routeId);
}

export function patientsPath(): string {
  return PATIENTS_PATH_PREFIX;
}

export function patientPath(patientId: string): string {
  return `${PATIENTS_PATH_PREFIX}/${encodeURIComponent(patientId)}`;
}

/** Canonical URL for one patient's view of a discovered route. */
export function patientRoutePath(
  patientId: string,
  routeId: string,
  view?: RouteView | null
): string {
  const path = `${patientPath(patientId)}/routes/${encodeURIComponent(routeId)}`;
  return view ? withViewParam(path, view) : path;
}

/** Parse the optional `?view=medical|patient` route presentation query. */
export function parseViewParam(search: string): RouteView | null {
  const value = new URLSearchParams(search).get("view");
  return value === "medical" || value === "patient" ? value : null;
}

/** Preserve other query parameters while setting the route's view query. */
export function withViewParam(path: string, view: RouteView): string {
  const queryIndex = path.indexOf("?");
  const pathname = queryIndex === -1 ? path : path.slice(0, queryIndex);
  const params = new URLSearchParams(queryIndex === -1 ? "" : path.slice(queryIndex + 1));
  params.set("view", view);
  return `${pathname}?${params.toString()}`;
}

function decodeSegment(segment: string): string {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

export type AppLocation =
  | { kind: "root" }
  | { kind: "patients" }
  | { kind: "patient"; patientId: string }
  | { kind: "route"; patientId: string; routeId: string }
  | { kind: "legacy-result"; routeId: string }
  | { kind: "unknown" };

/** Parse the client-side routes owned by the patient-centric app. */
export function parseAppLocation(pathname: string): AppLocation {
  const clean = pathname.replace(/\/+$/, "") || "/";
  if (clean === "/") return { kind: "root" };
  if (clean === PATIENTS_PATH_PREFIX) return { kind: "patients" };

  const patientRoute = new RegExp(
    `^${PATIENTS_PATH_PREFIX}/([^/]+)/routes/([^/]+)$`
  ).exec(clean);
  if (patientRoute) {
    return {
      kind: "route",
      patientId: decodeSegment(patientRoute[1]),
      routeId: decodeSegment(patientRoute[2])
    };
  }

  const patient = new RegExp(`^${PATIENTS_PATH_PREFIX}/([^/]+)$`).exec(clean);
  if (patient) return { kind: "patient", patientId: decodeSegment(patient[1]) };

  const routeId = parseResultRouteId(clean);
  if (routeId !== null) return { kind: "legacy-result", routeId };

  return { kind: "unknown" };
}

export function getStoredSelectedPatientId(): string | null {
  return sessionStorage.getItem(SELECTED_PATIENT_STORAGE_KEY);
}

export function persistSelectedPatientId(patientId: string | null): void {
  if (patientId === null) {
    sessionStorage.removeItem(SELECTED_PATIENT_STORAGE_KEY);
  } else {
    sessionStorage.setItem(SELECTED_PATIENT_STORAGE_KEY, patientId);
  }
}
