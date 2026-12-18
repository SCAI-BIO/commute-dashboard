import { UserRound } from "lucide-react";
import { pct } from "../../lib/format";
import { Card } from "../Card";
import { ResponseBadge, RiskBadge, RiskGaugeBar } from "../indicators";

interface ConfidenceControl {
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
  /** Fired when the user finishes dragging (mouse/touch/key release). */
  onCommit?: () => void;
}

export interface ConformalSummary {
  confidence_level?: number;
  label?: string;
  included_classes?: string[];
}

interface RiskCardProps {
  riskProbability: number;
  isHighRisk: boolean;
  /** When supplied (scientific view), shows the model-certainty slider. */
  confidence?: ConfidenceControl;
  /** Generic route-aware overrides. Defaults preserve the legacy card. */
  title?: string;
  label?: string;
  caption?: string;
  conformal?: ConformalSummary;
}

function formatScore(score: number): string {
  if (Number.isFinite(score) && score >= 0 && score <= 1) return pct(score);
  return Number.isFinite(score) ? score.toFixed(2) : "—";
}

function hasConformalSummary(conformal?: ConformalSummary): conformal is ConformalSummary {
  if (!conformal) return false;
  return (
    conformal.confidence_level !== undefined ||
    conformal.label !== undefined ||
    (conformal.included_classes?.length ?? 0) > 0
  );
}

/** Headline prediction card with a gauge and an optional certainty slider. */
export function RiskCard({
  riskProbability,
  isHighRisk,
  confidence,
  title = "Risk Assessment",
  label,
  caption = "Likelihood of treatment non-response within current regimen based on clinical and biological markers.",
  conformal
}: RiskCardProps) {
  const badge =
    label !== undefined ? (
      <ResponseBadge
        label={label}
        classes={
          isHighRisk
            ? "bg-red-300/70 text-red-900 dark:bg-red-900/50 dark:text-red-200"
            : "bg-emerald-200/70 text-emerald-900 dark:bg-emerald-900/50 dark:text-emerald-200"
        }
      />
    ) : (
      <RiskBadge isHighRisk={isHighRisk} />
    );

  return (
    <Card icon={UserRound} title={title} action={badge} className="flex flex-col">
      <p className="text-6xl font-bold text-slate-900 dark:text-slate-300 tracking-tight text-center mt-2">
        {formatScore(riskProbability)}
      </p>
      <RiskGaugeBar probability={riskProbability} />

      {hasConformalSummary(conformal) && (
        <dl className="mt-5 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
          {conformal.confidence_level !== undefined && (
            <>
              <dt className="text-slate-400 dark:text-slate-500">Confidence level</dt>
              <dd className="text-right font-medium text-slate-700 dark:text-slate-200">
                {conformal.confidence_level}%
              </dd>
            </>
          )}
          {conformal.label !== undefined && (
            <>
              <dt className="text-slate-400 dark:text-slate-500">Conformal label</dt>
              <dd className="text-right font-medium text-slate-700 dark:text-slate-200">{conformal.label}</dd>
            </>
          )}
          {(conformal.included_classes?.length ?? 0) > 0 && (
            <>
              <dt className="text-slate-400 dark:text-slate-500">Included classes</dt>
              <dd className="text-right font-medium text-slate-700 dark:text-slate-200">
                {conformal.included_classes?.join(", ")}
              </dd>
            </>
          )}
        </dl>
      )}

      {confidence && (
        <div className="mt-6">
          <label className="flex flex-col gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Model Certainty — Confidence Interval (%)
            </span>
            <input
              type="range"
              min={confidence.min}
              max={confidence.max}
              step={confidence.step}
              value={confidence.value}
              onChange={(event) => confidence.onChange(Number(event.target.value))}
              onMouseUp={() => confidence.onCommit?.()}
              onTouchEnd={() => confidence.onCommit?.()}
              onKeyUp={() => confidence.onCommit?.()}
              className="w-full accent-slate-900 dark:accent-slate-100"
            />
            <div className="flex justify-between text-[11px] text-slate-400 dark:text-slate-500">
              <span>{confidence.min}</span>
              <span>{confidence.value}</span>
              <span>{confidence.max}</span>
            </div>
          </label>
        </div>
      )}

      <p className="text-xs text-slate-400 dark:text-slate-500 leading-relaxed text-center mt-4">
        {caption}
        {confidence ? " using the specified model certainty." : ""}
      </p>
    </Card>
  );
}
