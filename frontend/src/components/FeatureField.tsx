import type { FeatureSchema } from "../api";
import { parseNumberValue } from "../lib/format";

interface FeatureFieldProps {
  feature: FeatureSchema;
  value: number;
  onChange: (featureId: string, value: number) => void;
  compact?: boolean;
}

const INPUT_CLASS =
  "w-full h-11 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500";

/**
 * Renders a single route-declared feature. Presentation is driven entirely by
 * the schema: numeric features use a slider by default (or a number input when
 * `widget: "number"`), categorical features use a select. `unit` and `help`
 * are optional hints.
 */
export function FeatureField({ feature, value, onChange }: FeatureFieldProps) {
  const inputId = `feature-${feature.id}`;
  const helpId = feature.help ? `${inputId}-help` : undefined;
  const min = feature.min ?? 0;
  const max = feature.max ?? 100;
  const step = feature.step ?? 1;
  const currentValue = Number.isFinite(value) ? value : feature.default;

  const label = (
    <label
      htmlFor={inputId}
      className="text-xs font-medium text-slate-600 dark:text-slate-300"
    >
      {feature.label}
      {feature.unit && (
        <span className="ml-1 font-normal text-slate-400 dark:text-slate-500">({feature.unit})</span>
      )}
    </label>
  );

  const help = feature.help ? (
    <span
      id={helpId}
      className="text-[11px] leading-relaxed text-slate-400 dark:text-slate-500"
    >
      {feature.help}
    </span>
  ) : null;

  if (feature.dtype === "categorical") {
    return (
      <div className="flex flex-col gap-1.5">
        {label}
        <select
          id={inputId}
          aria-describedby={helpId}
          value={String(currentValue)}
          onChange={(event) => onChange(feature.id, parseNumberValue(event.target.value))}
          className={`${INPUT_CLASS} appearance-none`}
        >
          {(feature.options ?? []).map((option) => (
            <option key={option.value} value={String(option.value)}>
              {option.label}
            </option>
          ))}
        </select>
        {help}
      </div>
    );
  }

  // Numeric: `number` is an explicit presentation hint; everything else keeps
  // the existing slider behavior (including missing or unknown widgets).
  if (feature.widget === "number") {
    return (
      <div className="flex flex-col gap-1.5">
        {label}
        <input
          id={inputId}
          type="number"
          min={min}
          max={max}
          step={step}
          value={currentValue}
          aria-describedby={helpId}
          onChange={(event) => onChange(feature.id, parseNumberValue(event.target.value))}
          className={INPUT_CLASS}
        />
        {help}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1.5">
      {label}
      <div className="flex items-center gap-3">
        <input
          id={inputId}
          type="range"
          min={min}
          max={max}
          step={step}
          value={currentValue}
          aria-describedby={helpId}
          onChange={(event) => onChange(feature.id, parseNumberValue(event.target.value))}
          className="w-full accent-slate-900 dark:accent-slate-100"
        />
        <output className="text-sm font-medium text-slate-800 dark:text-slate-200 min-w-10 text-right">
          {currentValue}
        </output>
      </div>
      {help}
    </div>
  );
}
