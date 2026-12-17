import { RotateCcw } from "lucide-react";

import type { PredictionRoute } from "../api";
import { Card } from "../components/Card";
import { FeatureField } from "../components/FeatureField";
import { OutputList } from "../components/outputs/OutputList";
import { resultEnvelope } from "../hooks/usePredictionRoutes";
import type { RouteEntry } from "../types";

interface PredictionRouteViewProps {
  route: PredictionRoute;
  entry: RouteEntry;
  onValueChange: (featureId: string, value: number) => void;
  onCalculate: () => void;
  onExplain: () => void;
  onReset: () => void;
}

/**
 * One discovery-driven route page: a form generated from the route's feature
 * specs, a Calculate action that always submits the current form state, and
 * outputs rendered only from that route's declared output descriptors.
 */
export function PredictionRouteView({
  route,
  entry,
  onValueChange,
  onCalculate,
  onExplain,
  onReset
}: PredictionRouteViewProps) {
  const isPredicting = entry.predictionStatus === "loading";
  const isExplaining = entry.explainStatus === "loading";
  const canExplain =
    Boolean(route.endpoints?.explain) ||
    (route.outputs ?? []).some((output) => output.type === "text_explanation");

  const envelope = resultEnvelope(entry);
  const isEmptyOutput =
    entry.predictionStatus === "success" &&
    envelope !== null &&
    envelope.outputs.length === 0 &&
    (route.outputs ?? []).length === 0;

  return (
    <div className="space-y-4">
      <Card title={route.label}>
        {route.description && (
          <p className="mb-5 text-sm leading-relaxed text-slate-500 dark:text-slate-400">
            {route.description}
          </p>
        )}

        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!isPredicting) onCalculate();
          }}
        >
          {(route.features ?? []).length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              This route has no configurable inputs.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              {(route.features ?? []).map((feature) => (
                <FeatureField
                  key={feature.id}
                  feature={feature}
                  value={entry.values[feature.id] ?? feature.default}
                  onChange={onValueChange}
                />
              ))}
            </div>
          )}

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={isPredicting}
              className="bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-sm font-semibold px-6 py-2.5 rounded-lg hover:bg-slate-700 dark:hover:bg-slate-300 disabled:opacity-50 transition-colors"
            >
              {isPredicting ? "Calculating…" : "Calculate"}
            </button>
            <button
              type="button"
              onClick={onReset}
              disabled={isPredicting}
              className="flex items-center gap-1.5 border border-slate-300 dark:border-slate-600 text-slate-700 dark:text-slate-300 text-sm font-semibold px-5 py-2.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-600 disabled:opacity-50 transition-colors"
            >
              <RotateCcw size={15} />
              Reset
            </button>
            {canExplain && (
              <button
                type="button"
                onClick={onExplain}
                disabled={isExplaining || isPredicting}
                className="border border-slate-300 dark:border-slate-600 text-slate-700 dark:text-slate-300 text-sm font-semibold px-5 py-2.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-600 disabled:opacity-50 transition-colors"
              >
                {isExplaining ? "Explaining…" : "Explain"}
              </button>
            )}
          </div>
        </form>
      </Card>

      {entry.predictionStatus === "loading" && (
        <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
          Calculating prediction…
        </p>
      )}

      {entry.predictionStatus === "error" && entry.error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 dark:border-red-900/60 bg-red-50 dark:bg-red-950/40 px-4 py-3 text-sm text-red-700 dark:text-red-300"
        >
          <span>{entry.error}</span>
          <button
            type="button"
            onClick={onCalculate}
            className="border border-red-300 dark:border-red-800 rounded-lg px-3 py-1.5 text-xs font-semibold"
          >
            Retry
          </button>
        </div>
      )}

      {entry.explanationError && (
        <p role="alert" className="text-sm text-red-600 dark:text-red-400">
          {entry.explanationError}
        </p>
      )}

      {entry.predictionStatus === "idle" && envelope === null && (
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Adjust the inputs and select Calculate to run this prediction route.
        </p>
      )}

      {isEmptyOutput && (
        <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
          This route returned no outputs for these inputs.
        </p>
      )}

      <OutputList route={route} envelope={envelope} />

      {envelope?.warnings && envelope.warnings.length > 0 && (
        <ul className="space-y-1 text-xs text-amber-700 dark:text-amber-300">
          {envelope.warnings.map((warning, index) => (
            <li key={`${warning}-${index}`}>{warning}</li>
          ))}
        </ul>
      )}

      {envelope?.disclaimer && (
        <p className="text-[11px] leading-relaxed text-slate-400 dark:text-slate-500">
          {envelope.disclaimer}
        </p>
      )}
    </div>
  );
}
