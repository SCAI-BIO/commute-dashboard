import { LEGACY_RESULT_ROUTE_IDS } from "../constants";

/** Role-based result ids from the legacy app (`/results/clinician` etc.). */
export function isLegacyRoleResultId(routeId: string): boolean {
  return (LEGACY_RESULT_ROUTE_IDS as readonly string[]).includes(routeId);
}
