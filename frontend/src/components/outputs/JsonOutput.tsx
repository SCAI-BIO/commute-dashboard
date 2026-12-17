import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { stringifyValue } from "./valueUtils";

/** Labeled JSON fallback used for unknown/malformed output types. */
export function JsonOutput({ block }: { block: OutputBlock }) {
  return (
    <Card title={block.label}>
      <pre
        data-testid="json-output"
        aria-label={`${block.label} (JSON)`}
        className="max-h-80 overflow-auto rounded-lg bg-slate-50 dark:bg-slate-800 p-3 text-xs leading-relaxed text-slate-700 dark:text-slate-200"
      >
        {stringifyValue(block.value)}
      </pre>
    </Card>
  );
}
