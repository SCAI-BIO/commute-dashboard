import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { ShapChart, type ShapEntry } from "../charts/ShapChart";
import { JsonOutput } from "./JsonOutput";
import { asRecord } from "./valueUtils";

function metadataText(block: OutputBlock, key: string): string | null {
  const value = block.metadata?.[key];
  return typeof value === "string" && value.trim().length > 0 ? value : null;
}

/**
 * `shap` output: an array of per-feature contribution entries.
 *
 * The COMMUTE route supplies per-feature risk-difference SHAP contrasts and
 * excludes the fixed exposure features. Its metadata describes that basis so
 * the chart is not confused with baseline risk alone or the factual exposed
 * risk. The classification block remains the authoritative risk difference.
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

  const basisDescription = metadataText(block, "basis_description");
  const basisNote = metadataText(block, "basis_note");
  const sumNote = metadataText(block, "sum_note");
  const chartNote = metadataText(block, "chart_note");
  const basisText = [basisDescription, basisNote, sumNote].filter(Boolean).join(" ");
  const hasBasisText = basisText.length > 0;

  return (
    <Card title={block.label}>
      {hasBasisText && (
        <p className="text-xs leading-relaxed text-slate-500 dark:text-slate-400">
          {basisText}
        </p>
      )}
      <div className={hasBasisText ? "mt-5" : undefined}>
        <ShapChart shapValues={entries} note={chartNote ?? undefined} />
      </div>
    </Card>
  );
}
