import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { asNumber, asRecord, asString, formatNumber } from "./valueUtils";

function rangeLabel(value: unknown): string | null {
  if (Array.isArray(value) && value.length === 2) {
    const low = asNumber(value[0]);
    const high = asNumber(value[1]);
    if (low !== null && high !== null) return `${low} to ${high}`;
  }
  const record = asRecord(value);
  if (!record) return null;
  const low = asNumber(record.min) ?? asNumber(record.low) ?? asNumber(record.lower);
  const high = asNumber(record.max) ?? asNumber(record.high) ?? asNumber(record.upper);
  return low !== null && high !== null ? `${low} to ${high}` : null;
}

/** `score` output: any finite named scalar(s) plus an optional range indicator. */
export function ScoreOutput({ block }: { block: OutputBlock }) {
  const value = asRecord(block.value) ?? {};
  const unit = asString(value.unit);
  const range = rangeLabel(value.range);
  const scalars = Object.entries(value).filter(
    ([key, entry]) => key !== "unit" && key !== "range" && asNumber(entry) !== null
  );

  return (
    <Card title={block.label}>
      {scalars.length > 0 ? (
        <div className="grid grid-cols-2 gap-4">
          {scalars.map(([key, entry]) => (
            <div key={key}>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                {key.replace(/_/g, " ")}
              </p>
              <p className="text-3xl font-bold text-slate-900 dark:text-slate-100">
                {formatNumber(asNumber(entry) ?? 0, unit)}
              </p>
            </div>
          ))}
        </div>
      ) : (
        <p className="text-sm text-slate-500 dark:text-slate-400">No score value was returned.</p>
      )}
      {range && (
        <p className="mt-4 text-xs text-slate-400 dark:text-slate-500">Declared range: {range}</p>
      )}
    </Card>
  );
}
