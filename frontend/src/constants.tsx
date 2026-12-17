/** sessionStorage key under which the Basic-auth Authorization header is cached. */
export const AUTH_HEADER_STORAGE_KEY = "commute-auth-header";

/** Path prefix for the discovery-driven result pages. */
export const RESULTS_PATH_PREFIX = "/results";

/**
 * Role-based result paths from the legacy app. They redirect client-side to the
 * first enabled discovered route.
 */
export const LEGACY_RESULT_ROUTE_IDS = ["patient", "clinician", "scientist"] as const;

export const PREVIEW_MODE_TEXT =
  "This interface is for demonstration only. It does not provide medical advice or definitive diagnosis and is not a certified medical product.";
