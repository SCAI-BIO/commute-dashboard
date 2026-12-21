import type { PatientFactor } from "../../lib/patientFactors";
import { Card } from "../Card";

interface PatientFactorCardProps {
  title: string;
  factors: PatientFactor[];
}

/** One patient-facing card listing up to three SHAP-derived factors. */
export function PatientFactorCard({ title, factors }: PatientFactorCardProps) {
  return (
    <Card title={title}>
      {factors.length > 0 && (
        <ul className="space-y-3">
          {factors.map((factor) => (
            <li key={factor.featureId} className="border-b border-slate-100 dark:border-slate-800 pb-3 last:border-b-0 last:pb-0">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  {factor.label}
                </p>
                {factor.valueLabel && (
                  <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                    {factor.valueLabel}
                  </p>
                )}
              </div>
              {factor.description && (
                <p className="mt-1 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
                  {factor.description}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
