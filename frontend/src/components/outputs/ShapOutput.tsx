import type { OutputBlock } from "../../api";
import { Card, SectionLabel } from "../Card";
import { ShapChart, type ShapEntry } from "../charts/ShapChart";
import { JsonOutput } from "./JsonOutput";
import { asNumber, asRecord } from "./valueUtils";

function withValue(entry: ShapEntry, valueKey: string): ShapEntry {
  const value = asNumber(entry[valueKey]);
  return value === null ? { ...entry, shap_value: 0 } : { ...entry, shap_value: value };
}

/**
 * `shap` output: an array of per-feature contribution entries.
 *
 * Counterfactual risk-difference routes can mark scenario-defining features
 * with `is_counterfactual_contrast` and supply factual SHAP values. Those
 * features are shown as a separate contrast group so they are not mistaken for
 * independent clinical predictors.
 */
export function ShapOutput({ block }: { block: OutputBlock }) {
  if (!Array.isArray(block.value)) {
    return <JsonOutput block={block} />;
  }
  const entries = block.value.filter(
    (entry): entry is ShapEntry => asRecord(entry) !== null
  );
  if (entries.length !== block.value.length) {
    return <JsonOutput block={block} />;
  }

  const grouped = entries.some(
    (entry) =>
      entry.is_counterfactual_contrast === true &&
      (asNumber(entry.shap_difference) !== null || asNumber(entry.shap_with_covid) !== null)
  );
  if (grouped) {
    const contrast = entries
      .filter((entry) => entry.is_counterfactual_contrast === true)
      .map((entry) => withValue(entry, "shap_difference"));
    const clinical = entries
      .filter((entry) => entry.is_counterfactual_contrast !== true)
      .map((entry) => withValue(entry, "shap_with_covid"));

    return (
      <Card title={block.label}>
        <p className="text-xs leading-relaxed text-slate-500 dark:text-slate-400">
          Clinical factors are ranked by their contribution to the factual model
          risk. The reported-infection contrast is shown separately and is not
          treated as an independent predictor.
        </p>
        {clinical.length > 0 && (
          <div className="mt-5">
            <SectionLabel>Clinical factors (factual risk)</SectionLabel>
            <ShapChart shapValues={clinical} showSectionLabels={false} />
          </div>
        )}
        {contrast.length > 0 && (
          <div className="mt-6">
            <SectionLabel>Counterfactual contrast</SectionLabel>
            <ShapChart shapValues={contrast} showSectionLabels={false} showNote={false} />
            <p className="text-[11px] leading-relaxed text-slate-400 dark:text-slate-500 mt-1">
              These features define the with-infection versus without-infection
              comparison; their contributions reconcile the risk difference.
            </p>
          </div>
        )}
      </Card>
    );
  }

  return (
    <Card title={block.label}>
      <ShapChart shapValues={entries} />
    </Card>
  );
}
