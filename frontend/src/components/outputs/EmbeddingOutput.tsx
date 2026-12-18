import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { JsonOutput } from "./JsonOutput";
import { asNumber, asRecord, asString } from "./valueUtils";

type EmbeddingPoint = {
  x: number;
  y: number;
  label?: string;
  classValue?: number;
};

function pointFrom(value: unknown, fallbackLabel?: string): EmbeddingPoint | null {
  if (Array.isArray(value) && value.length >= 2) {
    const x = asNumber(value[0]);
    const y = asNumber(value[1]);
    return x !== null && y !== null ? { x, y, label: fallbackLabel } : null;
  }
  const record = asRecord(value);
  if (!record) return null;
  const x = asNumber(record.x);
  const y = asNumber(record.y);
  if (x === null || y === null) return null;
  return {
    x,
    y,
    label: asString(record.label) ?? asString(record.class_label) ?? fallbackLabel,
    classValue: asNumber(record.class_value) ?? undefined
  };
}

function extractPoints(value: unknown): EmbeddingPoint[] | null {
  const record = asRecord(value);
  const raw = Array.isArray(value)
    ? value
    : Array.isArray(record?.points)
      ? record?.points
      : record?.coordinates;

  if (Array.isArray(raw)) {
    return raw
      .map((entry, index) => pointFrom(entry, `Point ${index + 1}`))
      .filter((point): point is EmbeddingPoint => point !== null);
  }

  const coordinates = asRecord(raw);
  if (!coordinates) return null;
  return Object.entries(coordinates)
    .map(([label, entry]) => pointFrom(entry, label))
    .filter((point): point is EmbeddingPoint => point !== null);
}

function colorFor(classValue?: number): string {
  if (classValue === 1) return "#c0705f";
  if (classValue === 0) return "#6b9e6b";
  return "#64748b";
}

/** `embedding` output: a dependency-free 2D point view. */
export function EmbeddingOutput({ block }: { block: OutputBlock }) {
  const points = extractPoints(block.value);
  if (points === null) {
    return <JsonOutput block={block} />;
  }
  if (points.length === 0) {
    return (
      <Card title={block.label}>
        <p className="text-sm text-slate-500 dark:text-slate-400">No embedding points were returned.</p>
      </Card>
    );
  }

  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const width = 320;
  const height = 200;
  const padding = 20;

  const plotX = (x: number) =>
    padding + ((x - minX) / (maxX - minX || 1)) * (width - padding * 2);
  const plotY = (y: number) =>
    height - padding - ((y - minY) / (maxY - minY || 1)) * (height - padding * 2);

  return (
    <Card title={block.label}>
      <svg
        role="img"
        aria-label={`${block.label} 2D embedding with ${points.length} points`}
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-56 rounded-lg bg-slate-50 dark:bg-slate-800"
      >
        <title>{block.label}</title>
        {points.map((point, index) => (
          <circle
            key={`${point.label ?? "point"}-${index}`}
            cx={plotX(point.x)}
            cy={plotY(point.y)}
            r={4}
            fill={colorFor(point.classValue)}
            fillOpacity={0.85}
          >
            <title>{point.label ?? `Point ${index + 1}`}</title>
          </circle>
        ))}
      </svg>
      <p className="mt-2 text-[11px] text-slate-400 dark:text-slate-500">
        Each point is one embedded item projected into two dimensions.
      </p>
    </Card>
  );
}
