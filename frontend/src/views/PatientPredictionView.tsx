import type { PatientRecord, PredictionEnvelope, PredictionRoute } from "../api";
import { Card } from "../components/Card";
import { PatientFactorCard } from "../components/patient/PatientFactorCard";
import { derivePatientFactors } from "../lib/patientFactors";
import { patientFirstName } from "../lib/patientFormat";
import type { RequestStatus } from "../types";

interface PatientPredictionViewProps {
  route: PredictionRoute;
  patient: PatientRecord;
  envelope: PredictionEnvelope | null;
  predictionStatus: RequestStatus;
  error: string | null;
  onRetry: () => void;
}

/**
 * Plain-language patient view. It presents the same route envelope as the
 * medical view, deriving strengths/action items from the route's SHAP output.
 */
export function PatientPredictionView({
  route,
  patient,
  envelope,
  predictionStatus,
  error,
  onRetry
}: PatientPredictionViewProps) {
  const greetingName = patientFirstName(patient);
  const introduction = route.patient_view?.introduction?.trim();
  const resultExplanation = route.patient_view?.result_explanation?.trim();
  const disclaimer = envelope?.disclaimer?.trim();
  const { strengths, actionItems } = derivePatientFactors(route, envelope);
  const hasAnyFactors = strengths.length > 0 || actionItems.length > 0;

  return (
    <div className="space-y-4">
      <Card>
        <h1 className="text-2xl font-semibold text-slate-900 dark:text-slate-100">
          {greetingName ? `Welcome, ${greetingName}.` : "Welcome."}
        </h1>
        {introduction && (
          <p className="mt-3 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
            {introduction}
          </p>
        )}
        {resultExplanation && (
          <p className="mt-3 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
            {resultExplanation}
          </p>
        )}
      </Card>

      {predictionStatus === "loading" && (
        <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
          Preparing your summary…
        </p>
      )}

      {predictionStatus === "error" && error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 dark:border-red-900/60 bg-red-50 dark:bg-red-950/40 px-4 py-3 text-sm text-red-700 dark:text-red-300"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={onRetry}
            className="border border-red-300 dark:border-red-800 rounded-lg px-3 py-1.5 text-xs font-semibold"
          >
            Retry
          </button>
        </div>
      )}

      {hasAnyFactors ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <PatientFactorCard title="Your Strengths" factors={strengths} />
          <PatientFactorCard title="Action Items" factors={actionItems} />
        </div>
      ) : (
        envelope !== null && (
          <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
            No factors identified.
          </p>
        )
      )}

      {disclaimer && (
        <p className="text-[11px] leading-relaxed text-slate-400 dark:text-slate-500">
          {disclaimer}
        </p>
      )}
    </div>
  );
}
