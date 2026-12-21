import { SectionLabel } from "../Card";

/** One contribution entry from a generic `shap` output block. */
export type ShapEntry = Record<string, unknown>;

interface ShapRow {
  name: string;
  value: number;
}

const MEDICATION_KEYWORDS = [
  "dose",
  "dosage",
  "adherence",
  "side effect",
  "sertraline",
  "lithium",
  "quetiapine",
  "medication",
  "crp",
  "il-6",
  "il6",
  "tnf",
  "cyp2d6",
  "proteomic",
  "genotype"
];

function textual(value: unknown): string | null {
  return typeof value === "string" && value.trim().length > 0 ? value : null;
}

function numeric(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function entryLabel(entry: ShapEntry, index: number): string {
  return (
    textual(entry.feature_label) ??
    textual(entry.label) ??
    textual(entry.name) ??
    textual(entry.feature_id) ??
    `Feature ${index + 1}`
  );
}

function entryValue(entry: ShapEntry): number {
  return (
    numeric(entry.shap_value) ??
    numeric(entry.contribution) ??
    numeric(entry.impact) ??
    numeric(entry.value) ??
    0
  );
}

function isMedicationFactor(label: string): boolean {
  const lower = label.toLowerCase();
  return MEDICATION_KEYWORDS.some((keyword) => lower.includes(keyword));
}

/** Split generic contribution entries into the two labelled groups. */
function partition(entries: ShapEntry[]): { clinical: ShapRow[]; medication: ShapRow[] } {
  const clinical: ShapRow[] = [];
  const medication: ShapRow[] = [];
  entries.forEach((entry, index) => {
    const label = entryLabel(entry, index);
    const row = { name: label, value: +entryValue(entry).toFixed(2) };
    (isMedicationFactor(label) ? medication : clinical).push(row);
  });
  const byMagnitude = (a: ShapRow, b: ShapRow) => Math.abs(b.value) - Math.abs(a.value);
  return { clinical: clinical.sort(byMagnitude), medication: medication.sort(byMagnitude) };
}

/**
 * Generic SHAP/contribution chart. Each row is a diverging bar around a centre
 * axis: bars to the right (positive) increase the outcome, bars to the left
 * decrease it. Works with any object carrying a label and a numeric
 * contribution, so new routes do not need frontend changes.
 */
export function ShapChart({
  shapValues,
  showSectionLabels = true,
  showNote = true,
  note
}: {
  shapValues: ShapEntry[];
  /** Hide the internal group labels when the caller already supplies a section. */
  showSectionLabels?: boolean;
  /** Hide the generic note when the caller supplies its own explanation. */
  showNote?: boolean;
  /** Override the generic contribution note with route-specific semantics. */
  note?: string;
}) {
  const entries = Array.isArray(shapValues) ? shapValues : [];
  if (entries.length === 0) {
    return <p className="text-sm text-slate-500 dark:text-slate-400">No feature contributions were returned.</p>;
  }

  const { clinical, medication } = partition(entries);
  const maxAbs = Math.max(0.001, ...entries.map((entry) => Math.abs(entryValue(entry))));

  return (
    <div className="space-y-5">
      {clinical.length > 0 && (
        <div>
          {showSectionLabels && <SectionLabel>Clinical Factors</SectionLabel>}
          <ShapRows rows={clinical} maxAbs={maxAbs} />
        </div>
      )}
      {medication.length > 0 && (
        <div>
          {showSectionLabels && <SectionLabel>Medication &amp; Bio-Markers</SectionLabel>}
          <ShapRows rows={medication} maxAbs={maxAbs} />
        </div>
      )}
      {showNote && (
        <p className="text-[11px] text-slate-400 dark:text-slate-500 leading-relaxed text-center pt-1">
          {note ??
            "Contribution values indicate how strongly each declared factor moves the prediction. Bars to the left decrease the outcome, while bars to the right increase it."}
        </p>
      )}
    </div>
  );
}

function ShapRows({ rows, maxAbs }: { rows: ShapRow[]; maxAbs: number }) {
  return (
    <div className="space-y-2">
      {rows.map((row) => (
        <ShapBar key={row.name} row={row} maxAbs={maxAbs} />
      ))}
    </div>
  );
}

function ShapBar({ row, maxAbs }: { row: ShapRow; maxAbs: number }) {
  const positive = row.value >= 0;
  const widthPct = (Math.abs(row.value) / maxAbs) * 48; // half-width, leave margin
  const fill = positive
    ? "linear-gradient(to right, #c9b7b0, #cf7a6d)"
    : "linear-gradient(to left, #a9c3a1, #b9c7b2)";

  return (
    <div className="grid grid-cols-[120px_1fr_44px] items-center gap-2">
      <span className="text-xs text-slate-600 dark:text-slate-300 truncate" title={row.name}>
        {row.name}
      </span>
      <div className="relative h-4">
        <div className="absolute inset-y-0 left-1/2 w-px bg-slate-200 dark:bg-slate-600" />
        <div
          className="absolute top-1/2 -translate-y-1/2 h-3 rounded-sm"
          style={{
            background: fill,
            width: `${widthPct}%`,
            left: positive ? "50%" : undefined,
            right: positive ? undefined : "50%"
          }}
        />
      </div>
      <span className={`text-xs font-medium text-right ${positive ? "text-rose-700 dark:text-rose-400" : "text-slate-500 dark:text-slate-400"}`}>
        {positive ? "+" : ""}
        {row.value.toFixed(2)}
      </span>
    </div>
  );
}
