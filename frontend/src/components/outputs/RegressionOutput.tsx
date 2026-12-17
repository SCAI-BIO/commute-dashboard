import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { JsonOutput } from "./JsonOutput";
import {
  asInterval,
  asNumber,
  asRecord,
  asString,
  formatNumber
} from "./valueUtils";

/** `regression` output: value + unit + optional interval. */
export function RegressionOutput({ block }: { block: OutputBlock }) {
  const value = asRecord(block.value);
  const number = asNumber(value?.value);
  if (number === null) {
    return <JsonOutput block={block} />;
  }
  const unit = asString(value?.unit);
  const interval = asInterval(value?.interval);

  return (
    <Card title={block.label}>
      <p className="text-4xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
        {formatNumber(number, unit)}
      </p>
      {interval && (
        <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
          Interval: {formatNumber(interval[0], unit)} to {formatNumber(interval[1], unit)}
        </p>
      )}
    </Card>
  );
}
