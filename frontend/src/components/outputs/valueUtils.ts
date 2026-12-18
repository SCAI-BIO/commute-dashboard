/** Defensive readers for the provisional `value`/`metadata` field sets. */

export type JsonRecord = Record<string, unknown>;

export function asRecord(value: unknown): JsonRecord | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as JsonRecord)
    : null;
}

export function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function asString(value: unknown): string | null {
  return typeof value === "string" && value.trim().length > 0 ? value : null;
}

export function asStringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

/** Extract an explicit anomaly boolean from the common value shapes. */
export function anomalyDetected(value: unknown): boolean | null {
  if (typeof value === "boolean") return value;
  const record = asRecord(value);
  if (!record) return null;
  for (const key of ["anomaly", "is_anomaly", "detected", "value"]) {
    if (typeof record[key] === "boolean") return record[key] as boolean;
  }
  return null;
}

export function asNumberArray(value: unknown): number[] | null {
  if (!Array.isArray(value)) return null;
  const numbers: number[] = [];
  for (const item of value) {
    const number = asNumber(item);
    if (number === null) return null;
    numbers.push(number);
  }
  return numbers;
}

/** A two-number interval: `[low, high]`, `{lower, upper}`, `{low, high}`, or `{min, max}`. */
export function asInterval(value: unknown): [number, number] | null {
  if (Array.isArray(value) && value.length === 2) {
    const low = asNumber(value[0]);
    const high = asNumber(value[1]);
    return low !== null && high !== null ? [low, high] : null;
  }
  const record = asRecord(value);
  if (!record) return null;
  const low = asNumber(record.lower) ?? asNumber(record.low) ?? asNumber(record.min);
  const high = asNumber(record.upper) ?? asNumber(record.high) ?? asNumber(record.max);
  return low !== null && high !== null ? [low, high] : null;
}

export function formatNumber(value: number, unit?: string | null): string {
  const formatted = Number.isInteger(value) ? String(value) : String(Number(value.toFixed(4)));
  return unit ? `${formatted} ${unit}` : formatted;
}

/** First non-empty metadata text among the given keys (e.g. scenario/group). */
export function metadataText(
  metadata: Record<string, unknown> | undefined,
  keys: string[]
): string | null {
  if (!metadata) return null;
  for (const key of keys) {
    const text = asString(metadata[key]);
    if (text) return text;
  }
  return null;
}

export function stringifyValue(value: unknown): string {
  if (value === undefined) return "No value returned.";
  try {
    return JSON.stringify(value, null, 2) ?? String(value);
  } catch {
    return String(value);
  }
}
