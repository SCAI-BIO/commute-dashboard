import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { ShapChart, type ShapEntry } from "../charts/ShapChart";
import { JsonOutput } from "./JsonOutput";
import { asRecord } from "./valueUtils";

/** `shap` output: an array of per-feature contribution entries. */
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

  return (
    <Card title={block.label}>
      <ShapChart shapValues={entries} />
    </Card>
  );
}
