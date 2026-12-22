import { useCallback, useEffect, useRef, useState } from "react";

import type { PatientRecord, PredictionRoute, RouteView } from "../api";
import { Card } from "../components/Card";
import { OutputList } from "../components/outputs/OutputList";
import { anomalyDetected } from "../components/outputs/valueUtils";
import { usePatientRouteInputs } from "../hooks/usePatientRouteInputs";
import { resultEnvelope } from "../hooks/usePredictionRoutes";
import { parseViewParam, withViewParam } from "../lib/auth";
import {
  formatFeatureValue,
  resolvedValuesForRoute
} from "../lib/patientFeatures";
import { patientDisplayName } from "../lib/patientFormat";
import { availableViews, resolveRouteView, viewLabel } from "../lib/routeView";
import type { RouteEntry } from "../types";
import { PatientPredictionView } from "./PatientPredictionView";

interface PredictionRouteViewProps {
  route: PredictionRoute;
  patient: PatientRecord;
  entry: RouteEntry;
  onEditPatient: () => void;
  onCalculate: (values: Record<string, number>) => void;
  onExplain: (values: Record<string, number>) => void;
  /** Drop a displayed result when the resolver returns different inputs. */
  onInvalidateResult: (patientId: string, routeId: string) => void;
  /** Requested view from the parent router; omitted lets the view read the URL. */
  view?: RouteView | null;
  onViewChange?: (view: RouteView) => void;
}

function inputSignature(values: Record<string, unknown>, missing: unknown[]): string {
  const sortedValues = Object.keys(values)
    .sort()
    .map((key) => [key, values[key]]);
  return JSON.stringify({ values: sortedValues, missing });
}

/**
 * One patient-centric route page. Inputs are resolved by the backend from the
 * selected patient; this view never renders a per-route input form.
 */
export function PredictionRouteView({
  route,
  patient,
  entry,
  onEditPatient,
  onCalculate,
  onExplain,
  onInvalidateResult,
  view,
  onViewChange
}: PredictionRouteViewProps) {
  const inputsApi = usePatientRouteInputs(patient.id, route.id);
  const inputsState = inputsApi.state;
  const routeViews = availableViews(route);
  const [standaloneSearch, setStandaloneSearch] = useState(() => window.location.search);

  useEffect(() => {
    if (view !== undefined) return;
    const onPopState = () => setStandaloneSearch(window.location.search);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [view]);

  const requestedView = view !== undefined ? view : parseViewParam(standaloneSearch);
  const activeView = resolveRouteView(route, requestedView);

  const changeView = useCallback(
    (nextView: RouteView) => {
      if (nextView === activeView) return;
      if (onViewChange) {
        onViewChange(nextView);
        return;
      }
      const nextUrl = withViewParam(
        `${window.location.pathname}${window.location.search}`,
        nextView
      );
      window.history.pushState({}, "", nextUrl);
      setStandaloneSearch(window.location.search);
    },
    [activeView, onViewChange]
  );

  const signature =
    inputsState.status === "ready"
      ? inputSignature(inputsState.inputs.values, inputsState.inputs.missing)
      : null;

  // Inputs can change when the patient profile is saved. Invalidate any
  // displayed result (and in-flight response) for this patient/route pair.
  useEffect(() => {
    if (signature === null) return;
    onInvalidateResult(patient.id, route.id);
  }, [patient.id, route.id, signature, onInvalidateResult]);

  const isPredicting = entry.predictionStatus === "loading";
  const isExplaining = entry.explainStatus === "loading";
  const canExplain =
    Boolean(route.endpoints?.explain) ||
    (route.outputs ?? []).some((output) => output.type === "text_explanation");

  const hasFeatures = (route.features ?? []).length > 0;
  const inputsReady = inputsState.status === "ready";
  const missing = inputsState.status === "ready" ? inputsState.inputs.missing : [];
  const requiredMissing = missing.filter((item) => item.required);
  const optionalMissing = missing.filter((item) => !item.required);
  const inputValues =
    inputsState.status === "ready" ? inputsState.inputs.values : {};
  const resolved =
    inputsState.status === "ready"
      ? route.features.filter((feature) =>
          Object.prototype.hasOwnProperty.call(inputValues, feature.id)
        )
      : [];
  const canRunPrediction =
    !isPredicting &&
    !isExplaining &&
    (!hasFeatures || (inputsReady && missing.length === 0));

  const runPrediction = useCallback(() => {
    if (hasFeatures) {
      if (inputsState.status !== "ready" || missing.length > 0) return;
      onCalculate(resolvedValuesForRoute(route, inputsState.inputs));
      return;
    }
    onCalculate({});
  }, [hasFeatures, inputsState, missing.length, onCalculate, route]);

  const explain = () => {
    if (!inputsReady || inputsState.status !== "ready" || missing.length > 0) {
      return;
    }
    onExplain(resolvedValuesForRoute(route, inputsState.inputs));
  };

  const envelope = resultEnvelope(entry);
  const anomalyOutput = envelope?.outputs.find((block) => block.type === "anomaly") ?? null;
  const anomaly = anomalyOutput ? anomalyDetected(anomalyOutput.value) : null;
  const displayEnvelope =
    envelope && anomalyOutput
      ? {
          ...envelope,
          outputs: envelope.outputs.filter((block) => block.id !== anomalyOutput.id)
        }
      : envelope;
  const displayOutputs =
    anomalyOutput && route.outputs
      ? route.outputs.filter((descriptor) => descriptor.id !== anomalyOutput.id)
      : route.outputs;
  const displayRoute =
    displayOutputs !== route.outputs ? { ...route, outputs: displayOutputs } : route;
  const isEmptyOutput =
    entry.predictionStatus === "success" &&
    envelope !== null &&
    envelope.outputs.length === 0 &&
    (route.outputs ?? []).length === 0;

  // Results belong to the resolved patient inputs. Run the route
  // automatically once those inputs are available, and again after the
  // profile changes invalidate the previous result. The signature guard keeps
  // StrictMode double-invocation and unrelated re-renders from re-posting.
  const autoRunRef = useRef<string | null>(null);
  const autoRunKey = `${patient.id}::${route.id}::${signature ?? "no-inputs"}`;
  useEffect(() => {
    if (!canRunPrediction) return;
    if (entry.predictionStatus !== "idle" || entry.prediction !== null) return;
    if (autoRunRef.current === autoRunKey) return;
    autoRunRef.current = autoRunKey;
    runPrediction();
  }, [
    autoRunKey,
    canRunPrediction,
    entry.prediction,
    entry.predictionStatus,
    runPrediction
  ]);

  return (
    <div className="space-y-4">
      {routeViews.length > 1 && (
        <div
          role="group"
          aria-label="Route view"
          className="flex w-fit items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-1"
        >
          {routeViews.map((routeView) => {
            const selected = routeView === activeView;
            return (
              <button
                key={routeView}
                type="button"
                aria-pressed={selected}
                onClick={() => changeView(routeView)}
                className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                  selected
                    ? "bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900"
                    : "text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
                }`}
              >
                {viewLabel(routeView)}
              </button>
            );
          })}
        </div>
      )}

      {activeView === "patient" ? (
        <PatientPredictionView
          route={route}
          patient={patient}
          envelope={envelope}
          predictionStatus={entry.predictionStatus}
          error={entry.error}
          onRetry={runPrediction}
        />
      ) : (
        <>
      <Card title={route.label}>
        <div className="mb-2 flex flex-wrap items-center gap-2 text-sm text-slate-500 dark:text-slate-400">
          <span>Patient:</span>
          <button
            type="button"
            onClick={onEditPatient}
            className="font-semibold text-slate-700 dark:text-slate-300 underline-offset-2 hover:underline"
          >
            {patientDisplayName(patient)}
          </button>
          {anomaly !== null && (
            <span
              className={
                anomaly
                  ? "rounded-md bg-rose-200/80 px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-rose-900 dark:bg-rose-900/60 dark:text-rose-100"
                  : "rounded-md bg-emerald-200/80 px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-emerald-900 dark:bg-emerald-900/60 dark:text-emerald-100"
              }
            >
              {anomaly ? "Anomaly detected" : "No anomaly"}
            </span>
          )}
          <span>
            · COVID-19 history: {patient.clinical_data.had_covid ? "Yes" : "No"}
          </span>
        </div>
        {anomaly === true && (
          <p
            role="note"
            className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200"
          >
            Caution: The patient is classified as an outlier in the context of
            the training dataset. Interpret predictions with care.
          </p>
        )}
        {route.description && (
          <p className="mb-5 text-sm leading-relaxed text-slate-500 dark:text-slate-400">
            {route.description}
          </p>
        )}

        {!hasFeatures ? (
          <p className="text-sm text-slate-500 dark:text-slate-400">
            This route requires no patient inputs and runs automatically.
          </p>
        ) : inputsState.status === "loading" || inputsState.status === "idle" ? (
          <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
            Loading resolved patient inputs…
          </p>
        ) : inputsState.status === "not-configured" ? (
          <div
            role="status"
            className="rounded-xl border border-amber-200 dark:border-amber-900/60 bg-amber-50 dark:bg-amber-950/40 px-4 py-3 text-sm text-amber-800 dark:text-amber-200"
          >
            <p className="font-semibold">This route does not declare patient inputs.</p>
            <p className="mt-1">{inputsState.message}</p>
            <p className="mt-1">
              Route views use the patient record only; there is no per-route form
              fallback. Ask an administrator to declare this route’s patient input
              mapping.
            </p>
          </div>
        ) : inputsState.status === "error" ? (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 dark:border-red-900/60 bg-red-50 dark:bg-red-950/40 px-4 py-3 text-sm text-red-700 dark:text-red-300"
          >
            <span>{inputsState.message}</span>
            <button
              type="button"
              onClick={inputsApi.reload}
              className="border border-red-300 dark:border-red-800 rounded-lg px-3 py-1.5 text-xs font-semibold"
            >
              Retry
            </button>
          </div>
        ) : (
          <>
            <section aria-label="Resolved patient inputs">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 mb-2">
                Resolved from the patient record
              </h3>
              {resolved.length === 0 ? (
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  No inputs could be resolved from this patient.
                </p>
              ) : (
                <dl className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-2">
                  {resolved.map((feature) => (
                    <div key={feature.id} className="flex items-baseline justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-1.5">
                      <dt className="text-xs text-slate-500 dark:text-slate-400">{feature.label}</dt>
                      <dd className="text-sm font-medium text-slate-900 dark:text-slate-100">
                        {formatFeatureValue(feature, inputValues[feature.id])}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
            </section>

            {missing.length > 0 && (
              <section aria-label="Missing patient inputs" className="mt-4 space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">
                  Missing inputs
                </h3>
                <ul className="space-y-1.5 text-sm">
                  {requiredMissing.map((item) => (
                    <li key={item.feature_id} className="flex flex-wrap items-center gap-2 text-red-700 dark:text-red-300">
                      <span className="font-medium">{item.label}</span>
                      <span className="text-xs">required</span>
                      <button
                        type="button"
                        onClick={onEditPatient}
                        className="text-xs font-semibold underline underline-offset-2"
                      >
                        Edit patient profile
                      </button>
                    </li>
                  ))}
                  {optionalMissing.map((item) => (
                    <li key={item.feature_id} className="text-slate-500 dark:text-slate-400">
                      <span className="font-medium">{item.label}</span>{" "}
                      <span className="text-xs">optional; no value resolved</span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  {requiredMissing.length > 0
                    ? "Add the missing required values to the patient profile before calculating."
                    : "Every declared route input must resolve before calculating; optional inputs use a resolver-declared default when one exists."}
                </p>
              </section>
            )}

            {missing.length === 0 && (
              <p className="mt-4 text-xs text-slate-500 dark:text-slate-400">
                The prediction updates automatically when the patient profile changes.
              </p>
            )}
          </>
        )}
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
            onClick={runPrediction}
            disabled={!canRunPrediction}
            className="border border-red-300 dark:border-red-800 rounded-lg px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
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

      {isEmptyOutput && (
        <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
          This route returned no outputs for these inputs.
        </p>
      )}

      <OutputList route={displayRoute} envelope={displayEnvelope} />

      {canExplain && envelope !== null && (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={explain}
            disabled={!canRunPrediction || isExplaining}
            className="border border-slate-300 dark:border-slate-600 text-slate-700 dark:text-slate-300 text-sm font-semibold px-5 py-2.5 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-600 disabled:opacity-50 transition-colors"
          >
            {isExplaining ? "Explaining…" : "Explain"}
          </button>
          {isExplaining && (
            <span role="status" className="text-sm text-slate-500 dark:text-slate-400">
              Generating explanation…
            </span>
          )}
        </div>
      )}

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
        </>
      )}
    </div>
  );
}
