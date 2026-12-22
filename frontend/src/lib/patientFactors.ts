import type {
  OutputBlock,
  PredictionEnvelope,
  PredictionRoute
} from "../api";
import { asNumber, asRecord, asString, type JsonRecord } from "../components/outputs/valueUtils";

/** One top factor derived from a route's `shap` output for the patient view. */
export type PatientFactor = {
  featureId: string;
  label: string;
  valueLabel: string | null;
  description: string;
  shapValue: number;
};

export type PatientFactors = {
  strengths: PatientFactor[];
  actionItems: PatientFactor[];
};

function cleanText(value: unknown): string | null {
  const text = asString(value);
  return text ? text.trim() : null;
}

/**
 * Locate the route's `shap` output block from discovery and the envelope.
 * The block is identified by output type/id only; no classification or
 * risk-difference output is required.
 */
export function findShapBlock(
  route: PredictionRoute,
  envelope: PredictionEnvelope | null
): OutputBlock | null {
  if (!envelope) return null;
  const descriptor = (route.outputs ?? []).find((output) => output.type === "shap");
  if (descriptor) {
    const byId = envelope.outputs.find(
      (block) => block.id === descriptor.id && block.type === "shap"
    );
    if (byId) return byId;
  }
  return envelope.outputs.find((block) => block.type === "shap") ?? null;
}

function guidanceForFeature(
  route: PredictionRoute,
  featureId: string,
  direction: "negative_contribution" | "positive_contribution"
): string | null {
  const feature = (route.features ?? []).find((candidate) => candidate.id === featureId);
  if (!feature) return null;
  return cleanText(feature.patient_guidance?.[direction]);
}

function factorFromEntry(
  route: PredictionRoute,
  entry: unknown
): PatientFactor | null {
  const record: JsonRecord | null = asRecord(entry);
  if (!record) return null;
  const shapValue = asNumber(record.shap_value);
  if (shapValue === null || shapValue === 0) return null;

  const featureId = cleanText(record.feature_id) ?? cleanText(record.feature_label);
  if (!featureId) return null;
  const feature = (route.features ?? []).find((candidate) => candidate.id === featureId);
  const label =
    cleanText(feature?.label) ??
    cleanText(record.feature_label) ??
    cleanText(record.label) ??
    featureId;
  const direction = shapValue < 0 ? "negative_contribution" : "positive_contribution";
  const description = guidanceForFeature(route, featureId, direction);
  if (!description) return null;

  return {
    featureId,
    label,
    valueLabel: cleanText(record.selected_value_label),
    description,
    shapValue
  };
}

function compareFeatureIds(a: PatientFactor, b: PatientFactor): number {
  if (a.featureId < b.featureId) return -1;
  if (a.featureId > b.featureId) return 1;
  return 0;
}

/**
 * Derive the top three strengths and action items from the route's SHAP block.
 * Direction comes only from the sign of `shap_value`; zero values are excluded.
 * Features lacking the direction-specific guidance text are filtered out
 * before the top-three limit is applied.
 */
export function derivePatientFactors(
  route: PredictionRoute,
  envelope: PredictionEnvelope | null
): PatientFactors {
  const block = findShapBlock(route, envelope);
  const entries = Array.isArray(block?.value) ? block.value : [];
  const factors = entries
    .map((entry) => factorFromEntry(route, entry))
    .filter((factor): factor is PatientFactor => factor !== null);

  const strengths = factors
    .filter((factor) => factor.shapValue < 0)
    .sort((a, b) => {
      const magnitude = Math.abs(b.shapValue) - Math.abs(a.shapValue);
      return magnitude !== 0 ? magnitude : compareFeatureIds(a, b);
    })
    .slice(0, 3);

  const actionItems = factors
    .filter((factor) => factor.shapValue > 0)
    .sort((a, b) => {
      const contribution = b.shapValue - a.shapValue;
      return contribution !== 0 ? contribution : compareFeatureIds(a, b);
    })
    .slice(0, 3);

  return { strengths, actionItems };
}
