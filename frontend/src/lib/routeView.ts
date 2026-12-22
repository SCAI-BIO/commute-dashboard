import type { PredictionRoute, RouteView } from "../api";

export function isRouteView(value: unknown): value is RouteView {
  return value === "medical" || value === "patient";
}

/** Filter configured views to the allowed set, preserving first-seen order. */
export function normalizeViews(value: unknown): RouteView[] {
  const views = Array.isArray(value)
    ? value.filter((item): item is RouteView => isRouteView(item))
    : [];
  const unique = Array.from(new Set(views));
  return unique.length > 0 ? unique : ["medical"];
}

/** Configured views for a route, with the historical medical default. */
export function availableViews(route: Pick<PredictionRoute, "views">): RouteView[] {
  return normalizeViews(route.views);
}

/** Resolve an absent, unknown, or unavailable requested view to the first configured view. */
export function resolveRouteView(
  route: Pick<PredictionRoute, "views">,
  requested: RouteView | null | undefined
): RouteView {
  const views = availableViews(route);
  return requested && views.includes(requested) ? requested : views[0];
}

export function viewLabel(view: RouteView): string {
  return view === "patient" ? "Patient" : "Medical";
}
