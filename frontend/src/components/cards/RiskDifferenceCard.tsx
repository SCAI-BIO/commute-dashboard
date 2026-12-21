import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";

import { pct } from "../../lib/format";
import { Card } from "../Card";
import { ResponseBadge } from "../indicators";

interface RiskDifferenceCardProps {
  title: string;
  label?: string;
  direction?: string;
  riskWithCovid: number;
  riskWithoutCovid: number;
  riskDifference: number;
}

type Tone = "increased" | "decreased" | "unchanged";

function toneOf(label: string | undefined, direction: string | undefined): Tone {
  if (direction === "increased" || direction === "decreased") return direction;
  if (label === "Increased risk") return "increased";
  if (label === "Decreased risk") return "decreased";
  return "unchanged";
}

function badgeClasses(tone: Tone): string {
  if (tone === "increased") {
    return "bg-rose-200/80 text-rose-900 dark:bg-rose-900/50 dark:text-rose-200";
  }
  if (tone === "decreased") {
    return "bg-emerald-200/80 text-emerald-900 dark:bg-emerald-900/50 dark:text-emerald-200";
  }
  return "bg-slate-200/80 text-slate-700 dark:bg-slate-800 dark:text-slate-200";
}

function barClasses(tone: Tone): string {
  if (tone === "increased") return "bg-rose-400/90 dark:bg-rose-500/80";
  if (tone === "decreased") return "bg-emerald-400/90 dark:bg-emerald-500/80";
  return "bg-sky-400/90 dark:bg-sky-500/80";
}

function differenceText(value: number): string {
  const points = value * 100;
  const prefix = points > 0 ? "+" : "";
  return `${prefix}${points.toFixed(1)} pp`;
}

function DifferenceIcon({ tone }: { tone: Tone }) {
  if (tone === "increased") return <ArrowUpRight size={26} aria-hidden="true" />;
  if (tone === "decreased") return <ArrowDownRight size={26} aria-hidden="true" />;
  return <Minus size={26} aria-hidden="true" />;
}

function ComparisonBar({
  label,
  value,
  max,
  barClass
}: {
  label: string;
  value: number;
  max: number;
  barClass: string;
}) {
  const width = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3 text-xs">
        <span className="text-slate-500 dark:text-slate-400">{label}</span>
        <span className="font-semibold text-slate-800 dark:text-slate-200">{pct(value)}</span>
      </div>
      <div className="mt-1.5 h-3 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
        <div
          className={`h-full rounded-full ${barClass}`}
          style={{ width: `${width}%` }}
        />
      </div>
    </div>
  );
}

/**
 * Risk-difference classification figure: a direct comparison with the
 * not-exposed baseline instead of a green-to-red single-risk gauge. Any
 * positive difference is treated as an increase, regardless of its absolute
 * size.
 */
export function RiskDifferenceCard({
  title,
  label,
  direction,
  riskWithCovid,
  riskWithoutCovid,
  riskDifference
}: RiskDifferenceCardProps) {
  const tone = toneOf(label, direction);
  const max = Math.max(riskWithCovid, riskWithoutCovid, 0);

  return (
    <Card
      title={title}
      action={
        <ResponseBadge
          label={label ?? "Risk difference"}
          classes={badgeClasses(tone)}
        />
      }
    >
      <div className="flex items-center justify-center gap-3 mt-2">
        <span
          className={
            tone === "increased"
              ? "text-rose-700 dark:text-rose-300"
              : tone === "decreased"
                ? "text-emerald-700 dark:text-emerald-300"
                : "text-slate-500 dark:text-slate-400"
          }
        >
          <DifferenceIcon tone={tone} />
        </span>
        <p className="text-5xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
          {differenceText(riskDifference)}
        </p>
      </div>
      <p className="mt-1 text-xs text-center text-slate-500 dark:text-slate-400">
        Estimated risk difference in percentage points versus the not-exposed
        baseline
      </p>

      <div className="mt-6 space-y-4">
        <ComparisonBar
          label="Not exposed (baseline)"
          value={riskWithoutCovid}
          max={max}
          barClass="bg-slate-400/80 dark:bg-slate-500/80"
        />
        <ComparisonBar
          label="With modeled COVID-19 exposure"
          value={riskWithCovid}
          max={max}
          barClass={barClasses(tone)}
        />
      </div>

      <p className="text-xs text-slate-400 dark:text-slate-500 leading-relaxed text-center mt-5">
        Model-estimated risk under a fixed, modeled COVID-19 exposure compared
        with the same profile without it. The exposure is a demo assumption, not
        patient-reported severity. The difference is model-based, not a
        validated causal estimate.
      </p>
    </Card>
  );
}
