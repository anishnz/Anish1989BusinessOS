/** Helpers for the FarmConnect pages (task F.1). */
import type { AvailabilityException, AvailabilitySlot, HoursRecord, StudentProfile, StudentStatus } from "./types";

export const MAX_FILE_BYTES = 5 * 1024 * 1024;
const OK_TYPES: Record<string, string[]> = { pdf: ["application/pdf"], jpg: ["image/jpeg"], jpeg: ["image/jpeg"], png: ["image/png"] };

/** A quick check before uploading (the server checks again, including the file's first bytes). "" means fine. */
export function fileProblem(file: { name: string; size: number; type: string }): string {
  const ext = file.name.includes(".") ? file.name.split(".").pop()!.toLowerCase() : "";
  if (!OK_TYPES[ext]) return "Upload a PDF, JPG or PNG file.";
  if (file.type && !OK_TYPES[ext].includes(file.type)) return "The file type does not match its name. Save it again as PDF, JPG or PNG.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_FILE_BYTES) return "The file is bigger than 5 MB. Take a smaller photo or scan.";
  return "";
}

/** What the student should do next, in one sentence. */
export function nextStep(p: Pick<StudentProfile, "status" | "status_reason" | "documents">): string {
  const rejected = p.documents.find((d) => d.status === "rejected");
  switch (p.status) {
    case "pending_email": return "Open the link in the email we sent you to check your email address.";
    case "pending_documents":
      return rejected ? `Your student ID was not accepted (${rejected.reason}). Upload a new one.` : "Upload a photo or scan of your student ID card.";
    case "under_review": return "Your student ID is being checked. We will email you the answer.";
    case "approved": return "You are verified.";
    case "expired": return "Your student ID has expired. Upload a current one.";
    case "rejected": return `Your account is not eligible: ${p.status_reason}`;
    case "suspended": return `Your account is suspended: ${p.status_reason}`;
    default: return "This account is closed.";
  }
}

export function canUpload(p: Pick<StudentProfile, "status" | "documents">): boolean {
  return ["pending_documents", "approved", "expired"].includes(p.status) && !p.documents.some((d) => d.status === "under_review");
}

/** Colour of the status pill: red needs action, green verified, plain otherwise. */
export function tone(status: StudentStatus): "needs" | "ok" | "" {
  if (status === "approved") return "ok";
  if (["under_review", "rejected", "suspended", "expired"].includes(status)) return "needs";
  return "";
}

/** 1536 -> "1.5 KB", 2_400_000 -> "2.3 MB". */
export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/* ---- Availability and hours (task F.2) ---- */

export const HOURS_NOTICE = "FarmConnect does not promise work or a number of hours. Check your own visa conditions with Immigration New Zealand.";
export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const REASONS: { value: AvailabilityException["reason"]; label: string }[] = [
  { value: "exam", label: "Exam" },
  { value: "holiday", label: "Holiday" },
  { value: "timetable", label: "Timetable change" },
  { value: "personal", label: "Personal" },
  { value: "other", label: "Other" },
];

/** "07:30" -> 450 minutes after midnight; null if the text is not a valid HH:MM time. */
export function minutes(time: string): number | null {
  const m = /^(\d{2}):(\d{2})(?::\d{2})?$/.exec(time);
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 23 || min > 59) return null;
  return h * 60 + min;
}

/** Hours between two times ("08:00", "12:30" -> 4.5). 0 when the end is not after the start. */
export function slotHours(start: string, end: string): number {
  const a = minutes(start);
  const b = minutes(end);
  if (a === null || b === null || b <= a) return 0;
  return (b - a) / 60;
}

/** Is a slot in use on this date (YYYY-MM-DD)? Empty dates mean open-ended. */
export function activeOn(slot: Pick<AvailabilitySlot, "effective_from" | "effective_until">, day: string): boolean {
  if (slot.effective_from && day < slot.effective_from) return false;
  if (slot.effective_until && day > slot.effective_until) return false;
  return true;
}

/** Total weekly hours of the slots in use on a date. */
export function weeklyTotal(slots: Pick<AvailabilitySlot, "start_time" | "end_time" | "effective_from" | "effective_until">[], day: string): number {
  return slots.filter((s) => activeOn(s, day)).reduce((sum, s) => sum + slotHours(s.start_time, s.end_time), 0);
}

type SlotLike = Pick<AvailabilitySlot, "weekday" | "start_time" | "end_time" | "effective_from" | "effective_until"> & { id?: string };

function rangesMeet(a: SlotLike, b: SlotLike): boolean {
  const aFrom = a.effective_from || "0000-01-01";
  const aTo = a.effective_until || "9999-12-31";
  const bFrom = b.effective_from || "0000-01-01";
  const bTo = b.effective_until || "9999-12-31";
  return aFrom <= bTo && bFrom <= aTo;
}

/** A quick check before saving a weekly slot (the server checks again). "" means fine. */
export function slotProblem(slot: SlotLike, others: SlotLike[]): string {
  const a = minutes(slot.start_time);
  const b = minutes(slot.end_time);
  if (a === null || b === null) return "Enter a start and end time.";
  if (b <= a) return "The end time must be after the start time.";
  if (slot.effective_from && slot.effective_until && slot.effective_until < slot.effective_from) return "The last date must be on or after the first date.";
  const clash = others.find((o) => o.id !== slot.id && o.weekday === slot.weekday && rangesMeet(o, slot)
    && minutes(o.start_time)! < b && a < minutes(o.end_time)!);
  if (clash) return `This overlaps your ${WEEKDAYS[slot.weekday]} time ${clash.start_time}–${clash.end_time}.`;
  return "";
}

/** Slots grouped Monday..Sunday, each day sorted by start time. */
export function byWeekday<T extends Pick<AvailabilitySlot, "weekday" | "start_time">>(slots: T[]): { day: string; slots: T[] }[] {
  return WEEKDAYS.map((day, i) => ({
    day,
    slots: slots.filter((s) => s.weekday === i).sort((x, y) => x.start_time.localeCompare(y.start_time)),
  }));
}

/** A quick check before saving a date exception. "" means fine. */
export function exceptionProblem(e: Pick<AvailabilityException, "start_date" | "end_date" | "kind" | "start_time" | "end_time">): string {
  if (!e.start_date || !e.end_date) return "Enter the first and last date.";
  if (e.end_date < e.start_date) return "The last date must be on or after the first date.";
  const days = (Date.parse(e.end_date) - Date.parse(e.start_date)) / 86_400_000;
  if (days > 120) return "Keep it to 120 days or less.";
  const hasStart = !!e.start_time;
  const hasEnd = !!e.end_time;
  if (hasStart !== hasEnd) return "Enter both times, or leave both empty.";
  if (e.kind === "available" && !hasStart) return "Enter the times you are free.";
  if (hasStart && slotHours(e.start_time!, e.end_time!) === 0) return "The end time must be after the start time.";
  return "";
}

/** "8.00" -> "8", "7.50" -> "7.5", null -> "–". */
export function hoursText(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "–";
  const n = Number(value);
  if (Number.isNaN(n)) return "–";
  return String(Math.round(n * 100) / 100);
}

/** A quick check before staff save an hours entry. "" means fine. */
export function hoursProblem(h: { date: string; scheduled_hours: string; actual_hours: string }): string {
  if (!h.date) return "Enter the date.";
  if (!h.scheduled_hours.trim() && !h.actual_hours.trim()) return "Enter scheduled hours, actual hours, or both.";
  for (const [label, raw] of [["Scheduled", h.scheduled_hours], ["Actual", h.actual_hours]] as const) {
    if (!raw.trim()) continue;
    const n = Number(raw);
    if (Number.isNaN(n) || n < 0 || n > 24) return `${label} hours must be between 0 and 24.`;
    if (Math.round(n * 4) !== n * 4) return `${label} hours must be in quarter hours (for example 7.25).`;
  }
  return "";
}

/** Short time for display: "08:00:00" -> "08:00". */
export function hhmm(time: string | null | undefined): string {
  return time ? time.slice(0, 5) : "";
}

/** Count of flagged hours entries. */
export function flaggedCount(records: Pick<HoursRecord, "flagged">[]): number {
  return records.filter((r) => r.flagged).length;
}

/** Today as YYYY-MM-DD in local time. */
export function today(now = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** Field messages from an API error body: {fields: {...}} (FarmConnect style) or {field: ["..."]} (DRF style). */
export function fieldErrors(data: unknown): Record<string, string> {
  if (!data || typeof data !== "object") return {};
  const d = data as Record<string, unknown>;
  const source = (d.fields && typeof d.fields === "object" ? d.fields : d) as Record<string, unknown>;
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(source)) {
    if (k === "detail" || k === "code") continue;
    const text = Array.isArray(v) ? v.join(" ") : typeof v === "string" ? v : "";
    if (text) out[k] = text;
  }
  return out;
}
