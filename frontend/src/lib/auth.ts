import {
  AUTH_HEADER_STORAGE_KEY,
  LEGACY_RESULT_ROUTE_IDS,
  RESULTS_PATH_PREFIX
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
