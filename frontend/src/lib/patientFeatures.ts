import type {
  FeatureOption,
  FeatureSchema,
  PatientRecord,
  PatientRouteInputs,
  PredictionRoute
} from "../api";

/**
 * Editable patient fields are derived from discovered route feature schemas
 * plus the resolver's `sources` metadata. The backend catalog is the single
 * source of truth; this module only projects the canonical ids that routes
 * actually consume.
 */
export type PatientFeatureField = FeatureSchema & {
  /** Canonical patient feature id (may differ from a route's feature id). */
  canonicalId: string;
  /** Discovered routes that consume this canonical feature. */
  routeIds: string[];
};

export type RouteInputsEntry = {
  route: PredictionRoute;
  inputs: PatientRouteInputs;
};

/** These live in patient columns, so the profile renders them separately. */
const DEMOGRAPHIC_IDS = new Set(["date_of_birth", "diagnosis"]);

type FieldBucket = {
  canonicalId: string;
  identity?: FeatureSchema;
  aliases: FeatureSchema[];
  routeIds: string[];
};

function isNumericFeature(feature: FeatureSchema): boolean {
  return feature.dtype === "numeric";
}

function uniqueOptions(options: FeatureOption[]): FeatureOption[] {
  const byValue = new Map<string, FeatureOption>();
  for (const option of options) {
    const key = JSON.stringify(option.value);
    if (!byValue.has(key)) byValue.set(key, option);
  }
  return Array.from(byValue.values());
}

function mergeField(bucket: FieldBucket): PatientFeatureField {
  const base = bucket.identity ?? bucket.aliases[0];
  const all = bucket.identity ? [bucket.identity, ...bucket.aliases] : bucket.aliases;

  const merged: PatientFeatureField = {
    ...base,
    id: bucket.canonicalId,
    canonicalId: bucket.canonicalId,
    routeIds: [...bucket.routeIds]
  };

  if (isNumericFeature(base)) {
    const mins = all.map((feature) => feature.min).filter((value): value is number => value !== undefined);
    const maxes = all.map((feature) => feature.max).filter((value): value is number => value !== undefined);
    const steps = all
      .map((feature) => feature.step)
      .filter((value): value is number => value !== undefined && value > 0);
    if (mins.length > 0) merged.min = Math.min(...mins);
    if (maxes.length > 0) merged.max = Math.max(...maxes);
    if (steps.length > 0) merged.step = Math.min(...steps);
  } else {
    merged.options = uniqueOptions(
      all.flatMap((feature) => feature.options ?? [])
    );
  }

  merged.category = base.category ?? all.find((feature) => feature.category)?.category;
  merged.unit = base.unit ?? all.find((feature) => feature.unit)?.unit;
  merged.help = base.help ?? all.find((feature) => feature.help)?.help;
  if (base.required === undefined) {
    merged.required = all.find((feature) => feature.required !== undefined)?.required;
  }

  return merged;
}

/**
 * Deduplicate editable fields by canonical source id, preserving discovery
 * order. A route whose feature id equals the canonical id supplies the
 * preferred presentation; constraints are widened across every route so a
 * value valid on one route is not rejected by the profile form.
 */
export function derivePatientFeatureFields(
  entries: RouteInputsEntry[]
): PatientFeatureField[] {
  const buckets = new Map<string, FieldBucket>();

  for (const { route, inputs } of entries) {
    for (const feature of route.features ?? []) {
      const source = inputs.sources?.[feature.id];
      if (!source || source.kind !== "patient_feature" || !source.id) continue;
      if (DEMOGRAPHIC_IDS.has(source.id)) continue;

      const bucket = buckets.get(source.id) ?? {
        canonicalId: source.id,
        aliases: [],
        routeIds: []
      };
      if (feature.id === source.id) {
        bucket.identity = feature;
      } else {
        bucket.aliases.push(feature);
      }
      if (!bucket.routeIds.includes(route.id)) bucket.routeIds.push(route.id);
      buckets.set(source.id, bucket);
    }
  }

  return Array.from(buckets.values())
    .filter((bucket) => bucket.identity !== undefined || bucket.aliases.length > 0)
    .map(mergeField);
}

/** Current stored value for a derived field, if the patient has one. */
export function patientFeatureValue(
  patient: PatientRecord,
  canonicalId: string
): unknown {
  return patient.clinical_data.clinical_features[canonicalId];
}

/**
 * Build the `/predict` payload from the resolver response. Only route-declared
 * features with a resolved numeric value are included; the browser never
 * substitutes per-route defaults for missing inputs.
 */
export function resolvedValuesForRoute(
  route: PredictionRoute,
  inputs: PatientRouteInputs
): Record<string, number> {
  const values: Record<string, number> = {};
  for (const feature of route.features ?? []) {
    const value = inputs.values?.[feature.id];
    if (typeof value === "number" && Number.isFinite(value)) {
      values[feature.id] = value;
    }
  }
  return values;
}

export function formatFeatureValue(feature: FeatureSchema, value: unknown): string {
  if (value === undefined || value === null) return "—";
  if (feature.dtype === "categorical") {
    const option = (feature.options ?? []).find((candidate) => candidate.value === value);
    if (option) return option.label;
  }
  if (typeof value === "number") {
    return feature.unit ? `${value} ${feature.unit}` : String(value);
  }
  return String(value);
}
