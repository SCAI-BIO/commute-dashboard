import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { JsonOutput } from "./JsonOutput";
import { asRecord } from "./valueUtils";

function booleanValue(value: unknown): boolean | null {
  if (typeof value === "boolean") return value;
  const record = asRecord(value);
  if (!record) return null;
  for (const key of ["anomaly", "is_anomaly", "detected", "value"]) {
    if (typeof record[key] === "boolean") return record[key] as boolean;
  }
  return null;
}

/** `anomaly` output: explicit yes/no state. */
export function AnomalyOutput({ block }: { block: OutputBlock }) {
  const detected = booleanValue(block.value);
  if (detected === null) {
    return <JsonOutput block={block} />;
  }

  return (
    <Card title={block.label}>
      <div
        role="status"
        className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold ${
          detected
            ? "bg-red-300/70 text-red-900 dark:bg-red-900/50 dark:text-red-200"
            : "bg-emerald-200/70 text-emerald-900 dark:bg-emerald-900/50 dark:text-emerald-200"
        }`}
      >
        {detected ? "Anomaly detected" : "No anomaly detected"}
      </div>
    </Card>
  );
}
