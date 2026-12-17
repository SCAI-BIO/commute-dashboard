import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  XAxis,
  YAxis
} from "recharts";
import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { JsonOutput } from "./JsonOutput";
import {
  asNumber,
  asNumberArray,
  asRecord,
  asString,
  formatNumber,
  metadataText
} from "./valueUtils";

const AXIS_COLOR = "#94a3b8";

type DifferenceDatum = { time: number; difference: number; band?: [number, number] };

/** `ite` output: scalar individualized treatment effect plus an optional difference curve. */
export function IteOutput({ block }: { block: OutputBlock }) {
  const value = asRecord(block.value);
  const estimate = asNumber(value?.estimate);
  if (estimate === null) {
    return <JsonOutput block={block} />;
  }

  const unit = asString(value?.unit);
  const contrast = metadataText(block.metadata, ["contrast"]);

  const scalarLower = asNumber(value?.lower);
  const scalarUpper = asNumber(value?.upper);

  const time = asNumberArray(value?.time);
  const difference = asNumberArray(value?.difference);
  const canDrawCurve =
    time !== null &&
    difference !== null &&
    time.length > 0 &&
    time.length === difference.length;

  const lower = asNumberArray(value?.lower);
  const upper = asNumberArray(value?.upper);
  const hasBand =
    canDrawCurve &&
    lower !== null &&
    upper !== null &&
    lower.length === time.length &&
    upper.length === time.length;

  const data: DifferenceDatum[] = canDrawCurve
    ? time.map((point, index) => ({
        time: point,
        difference: difference[index],
        band: hasBand ? ([lower[index], upper[index]] as [number, number]) : undefined
      }))
    : [];

  return (
    <Card title={block.label}>
      <div data-testid="ite-output">
        {contrast && (
          <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Contrast: {contrast}
          </p>
        )}
        <p className="text-4xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
          {formatNumber(estimate, unit)}
        </p>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          Individualized treatment effect
          {scalarLower !== null && scalarUpper !== null
            ? ` (95% CI ${formatNumber(scalarLower, unit)} to ${formatNumber(scalarUpper, unit)})`
            : ""}
        </p>

        {canDrawCurve && (
          <div className="mt-5" data-testid="ite-difference-curve">
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Difference over time
            </p>
            <ResponsiveContainer width="100%" height={200}>
              <ComposedChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="4 4" stroke="currentColor" strokeOpacity={0.1} vertical={false} />
                <XAxis
                  dataKey="time"
                  type="number"
                  tick={{ fontSize: 10, fill: AXIS_COLOR }}
                  axisLine={{ stroke: "currentColor", strokeOpacity: 0.15 }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fontSize: 10, fill: AXIS_COLOR }}
                  axisLine={false}
                  tickLine={false}
                  width={40}
                />
                {hasBand && (
                  <Area
                    type="monotone"
                    dataKey="band"
                    stroke="none"
                    fill="#475569"
                    fillOpacity={0.16}
                    isAnimationActive={false}
                    name="Confidence interval"
                  />
                )}
                <Line
                  type="monotone"
                  dataKey="difference"
                  stroke="#1e293b"
                  strokeWidth={2.5}
                  dot={false}
                  isAnimationActive={false}
                  name="Difference"
                />
              </ComposedChart>
            </ResponsiveContainer>
            <div className="mt-2 flex flex-wrap items-center justify-center gap-x-6 gap-y-1.5">
              <span className="text-[11px] text-slate-500 dark:text-slate-400">Difference curve</span>
              {hasBand && (
                <span className="text-[11px] text-slate-500 dark:text-slate-400">95% confidence interval</span>
              )}
              {unit && <span className="text-[11px] text-slate-500 dark:text-slate-400">Unit: {unit}</span>}
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}
