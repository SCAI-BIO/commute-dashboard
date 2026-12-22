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

/** Local calendar date as "YYYY-MM-DD", suitable for a date input `max`. */
export function todayIsoDate(): string {
  const today = new Date();
  const month = String(today.getMonth() + 1).padStart(2, "0");
  const day = String(today.getDate()).padStart(2, "0");
  return `${today.getFullYear()}-${month}-${day}`;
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

/** First name for greetings, falling back to the display name when unavailable. */
export function patientFirstName(patient: PatientRecord): string | null {
  const first = patient.first_name?.trim();
  if (first) return first;
  const displayName = patientDisplayName(patient);
  return displayName.length > 0 ? displayName : null;
}
