import { AlertTriangle, CheckCircle2, ShieldCheck } from "lucide-react";

import type { PatientFactor } from "../../lib/patientFactors";

type PatientFactorTone = "strength" | "action";

interface PatientFactorCardProps {
  tone: PatientFactorTone;
  factors: PatientFactor[];
}

/**
 * One patient-facing card listing up to three SHAP-derived factors, using the
 * legacy patient-view visual language: green strengths, red action items.
 */
export function PatientFactorCard({ tone, factors }: PatientFactorCardProps) {
  const isStrength = tone === "strength";
  const title = isStrength ? "Your Strengths" : "Action Items";
  const headerClass = isStrength
    ? "bg-emerald-100 dark:bg-emerald-900/50 text-emerald-800 dark:text-emerald-200"
    : "bg-red-300/70 dark:bg-red-900/50 text-red-900 dark:text-red-200";
  const chipClass = isStrength
    ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-200"
    : "bg-red-300/70 text-red-900 dark:bg-red-900/50 dark:text-red-200";
  const HeaderIcon = isStrength ? ShieldCheck : AlertTriangle;
  const RowIcon = isStrength ? CheckCircle2 : AlertTriangle;
  const headerIconClass = isStrength
    ? "text-emerald-800 dark:text-emerald-300"
    : "text-red-900 dark:text-red-300";

  return (
    <article className="rounded-xl border border-slate-200/70 dark:border-slate-700/70 overflow-hidden">
      <header
        className={`flex items-center justify-between px-6 py-3.5 ${headerClass}`}
      >
        <h2 className="text-base font-bold">{title}</h2>
        <HeaderIcon size={18} className={headerIconClass} aria-hidden="true" />
      </header>
      <div className="bg-white dark:bg-slate-800 p-6 space-y-4">
        {factors.length > 0 && (
          <ul className="space-y-4">
            {factors.map((factor) => (
              <li key={factor.featureId} className="flex items-start gap-3">
                <span
                  className={`flex-none flex items-center justify-center w-8 h-8 rounded-lg ${chipClass}`}
                >
                  <RowIcon size={16} aria-hidden="true" />
                </span>
                <div className="leading-snug min-w-0">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                    <p className="text-sm font-semibold text-slate-900 dark:text-slate-300">
                      {factor.label}
                    </p>
                    {factor.valueLabel && (
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        {factor.valueLabel}
                      </p>
                    )}
                  </div>
                  <p className="text-sm leading-relaxed text-slate-600 dark:text-slate-300 mt-0.5">
                    {factor.description}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </article>
  );
}
