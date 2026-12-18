import type { PatientRecord } from "../api";

const dateFormat = new Intl.DateTimeFormat(undefined, {
  year: "numeric",
  month: "short",
  day: "numeric"
});

/** Parse a "YYYY-MM-DD" string as a local date (avoids the UTC shift). */
export function parseIsoDate(iso: string): Date | null {
  const [year, month, day] = iso.split("-").map(Number);
  if (!year || !month || !day) return null;
  const date = new Date(year, month - 1, day);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDate(iso: string): string {
  const date = parseIsoDate(iso);
  return date ? dateFormat.format(date) : iso;
}

export function ageFromDateOfBirth(iso: string): number | null {
  const dob = parseIsoDate(iso);
  if (!dob) return null;
  const today = new Date();
  const hadBirthday =
    today.getMonth() > dob.getMonth() ||
    (today.getMonth() === dob.getMonth() && today.getDate() >= dob.getDate());
  return today.getFullYear() - dob.getFullYear() - (hadBirthday ? 0 : 1);
}

export function formatTimestamp(timestamp: string): string {
  const date = new Date(timestamp);
  return Number.isNaN(date.getTime()) ? "—" : dateFormat.format(date);
}

export function patientDisplayName(patient: PatientRecord): string {
  return `${patient.first_name} ${patient.last_name}`.trim();
}

/** "F33.1 — Major depressive disorder…" → code + optional description. */
export function splitDiagnosis(diagnosis: string): {
  code: string;
  description: string | null;
} {
  const [code, ...rest] = diagnosis.split(" — ");
  return {
    code: code.trim(),
    description: rest.length > 0 ? rest.join(" — ").trim() : null
  };
}
