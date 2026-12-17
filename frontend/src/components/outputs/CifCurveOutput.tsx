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
  asNumberArray,
  asRecord,
  asString,
  formatNumber,
  metadataText
} from "./valueUtils";

const AXIS_COLOR = "#94a3b8";

type CifDatum = { time: number; value: number; band?: [number, number] };

function buildData(block: OutputBlock): { data: CifDatum[]; hasBand: boolean; unit?: string } | null {
  const value = asRecord(block.value);
  const time = asNumberArray(value?.time);
  const values = asNumberArray(value?.values);
  if (!time || !values || time.length === 0 || time.length !== values.length) return null;

  const lower = asNumberArray(value?.lower);
  const upper = asNumberArray(value?.upper);
  const hasBand =
    lower !== null &&
    upper !== null &&
    lower.length === time.length &&
    upper.length === time.length;

  const data = time.map((point, index) => ({
    time: point,
    value: values[index],
    band: hasBand ? ([lower[index], upper[index]] as [number, number]) : undefined
  }));
  return { data, hasBand, unit: asString(value?.unit) ?? undefined };
}

function CifCurveChart({ block, counterfactual }: { block: OutputBlock; counterfactual: boolean }) {
  const parsed = buildData(block);
  if (!parsed) {
    return <JsonOutput block={block} />;
  }

  const { data, hasBand, unit } = parsed;
  const scenario = metadataText(block.metadata, ["scenario", "group"]);
  const title = scenario ? `${block.label} — ${scenario}` : block.label;
  const stroke = counterfactual ? "#c0705f" : "#1e293b";
  const first = data[0];
  const last = data[data.length - 1];

  return (
    <Card title={title}>
      <div data-testid={counterfactual ? "counterfactual-cif-curve" : "cif-curve"}>
        <ResponsiveContainer width="100%" height={220}>
          <ComposedChart data={data} margin={{ top: 12, right: 16, left: 0, bottom: 4 }}>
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
                fill={stroke}
                fillOpacity={0.16}
                isAnimationActive={false}
                name="Confidence interval"
              />
            )}
            <Line
              type="monotone"
              dataKey="value"
              stroke={stroke}
              strokeWidth={2.5}
              strokeDasharray={counterfactual ? "6 4" : undefined}
              dot={false}
              isAnimationActive={false}
              name={counterfactual ? "Counterfactual" : "Factual"}
            />
          </ComposedChart>
        </ResponsiveContainer>

        <div className="mt-3 flex flex-wrap items-center justify-center gap-x-6 gap-y-1.5">
          <LegendItem
            color={stroke}
            label={counterfactual ? "Counterfactual CIF" : "Factual CIF"}
            dashed={counterfactual}
          />
          {hasBand && <LegendItem color={stroke} label="Confidence interval" faded />}
          {unit && <span className="text-[11px] text-slate-500 dark:text-slate-400">Unit: {unit}</span>}
        </div>

        <p className="sr-only">
          {`From time ${formatNumber(first.time)} to ${formatNumber(last.time)}, the value goes from ${formatNumber(first.value, unit)} to ${formatNumber(last.value, unit)}.`}
        </p>
      </div>
    </Card>
  );
}

function LegendItem({ color, label, dashed, faded }: { color: string; label: string; dashed?: boolean; faded?: boolean }) {
  return (
    <div className="flex items-center gap-1.5">
      <svg width="20" height="8" aria-hidden>
        <line
          x1="0"
          y1="4"
          x2="20"
          y2="4"
          stroke={color}
          strokeOpacity={faded ? 0.3 : 1}
          strokeWidth={faded ? 8 : 2.5}
          strokeDasharray={dashed ? "5 4" : undefined}
        />
      </svg>
      <span className="text-[11px] text-slate-500 dark:text-slate-400">{label}</span>
    </div>
  );
}

/** `cif_curve` output. */
export function CifCurveOutput({ block }: { block: OutputBlock }) {
  return <CifCurveChart block={block} counterfactual={false} />;
}

/** `counterfactual_cif_curve` output, visually distinguished from the factual curve. */
export function CounterfactualCifCurveOutput({ block }: { block: OutputBlock }) {
  return <CifCurveChart block={block} counterfactual />;
}
