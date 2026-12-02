/** Helpers for the FarmConnect pages (task F.1). */
import type {
  ApplicationStatus, AvailabilityException, AvailabilitySlot, DriverLicenceDocument, DriverStatus, FarmCategory, FarmStatus,
  HoursRecord, JobCard, JobStatus, StudentProfile, StudentStatus, VehicleStatus, WorkType,
} from "./types";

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
/** The student ID documents only (a driver licence photo belongs to the driver page, task F.4). */
export function studentIdDocuments<T extends { kind?: string }>(documents: T[]): T[] {
  return documents.filter((d) => d.kind !== "driver_licence");
}

export function nextStep(p: Pick<StudentProfile, "status" | "status_reason" | "documents">): string {
  const rejected = studentIdDocuments(p.documents).find((d) => d.status === "rejected");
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
  return ["pending_documents", "approved", "expired"].includes(p.status) && !studentIdDocuments(p.documents).some((d) => d.status === "under_review");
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

/* ---- Farms, jobs and applications (task F.3) ---- */

export const JOBS_NOTICE = "FarmConnect does not promise a job, hours or pay. Pay is shown as the farm told us. Check your own visa conditions with Immigration New Zealand.";
export const PAY_NOTE = "As the farm told us, not a promise.";

export const WORK_TYPES: { value: WorkType; label: string }[] = [
  { value: "picking", label: "Picking" },
  { value: "packing", label: "Packing" },
  { value: "pruning", label: "Pruning" },
  { value: "thinning", label: "Thinning" },
  { value: "planting", label: "Planting" },
  { value: "harvesting", label: "Harvesting" },
  { value: "general", label: "General farm work" },
];

export const FARM_CATEGORIES: { value: FarmCategory; label: string }[] = [
  { value: "kiwifruit", label: "Kiwifruit" },
  { value: "avocado", label: "Avocado" },
  { value: "orchard", label: "Orchard" },
  { value: "berries", label: "Berries" },
  { value: "vegetables", label: "Vegetables" },
  { value: "dairy", label: "Dairy" },
  { value: "packhouse", label: "Packhouse" },
  { value: "other", label: "Other" },
];

export const FARM_STATUSES: { value: FarmStatus; label: string }[] = [
  { value: "draft", label: "Draft" },
  { value: "published", label: "Published" },
  { value: "archived", label: "Archived" },
];

export const APPLICATION_LABELS: Record<ApplicationStatus, string> = {
  applied: "Applied",
  under_review: "Being looked at",
  shortlisted: "Shortlisted",
  accepted: "Accepted",
  rejected: "Not successful",
  withdrawn: "Withdrawn",
  completed: "Completed",
};

/** The status moves staff may make from each status (mirrors the server). */
export const STAFF_MOVES: Record<ApplicationStatus, ApplicationStatus[]> = {
  applied: ["under_review", "shortlisted", "rejected"],
  under_review: ["shortlisted", "accepted", "rejected"],
  shortlisted: ["accepted", "rejected"],
  accepted: ["completed", "rejected"],
  rejected: [],
  withdrawn: [],
  completed: [],
};

/** Button text for a staff move. */
export const MOVE_LABELS: Record<ApplicationStatus, string> = {
  applied: "Applied",
  under_review: "Look at it",
  shortlisted: "Shortlist",
  accepted: "Accept",
  rejected: "Reject",
  withdrawn: "Withdraw",
  completed: "Mark completed",
};

export function staffMoves(status: ApplicationStatus): ApplicationStatus[] {
  return STAFF_MOVES[status] ?? [];
}

/** An application that still counts (not rejected or withdrawn). */
export function isActiveApplication(status: ApplicationStatus): boolean {
  return status !== "rejected" && status !== "withdrawn";
}

/** Students may withdraw while the application is still open. */
export function canWithdraw(status: ApplicationStatus): boolean {
  return status === "applied" || status === "under_review" || status === "shortlisted";
}

/** Colour of an application status pill. */
export function applicationTone(status: ApplicationStatus): "ok" | "needs" | "" {
  if (status === "accepted" || status === "completed") return "ok";
  if (status === "rejected") return "needs";
  return "";
}

export type JobState = "draft" | "open" | "deadline_passed" | "ended" | "closed";

/** Where a job is in its life, on a given day (YYYY-MM-DD). */
export function jobState(job: { status: JobStatus; end_date: string; application_deadline: string | null }, day: string): JobState {
  if (job.status === "draft") return "draft";
  if (job.status === "closed") return "closed";
  if (job.end_date < day) return "ended";
  if (job.application_deadline && job.application_deadline < day) return "deadline_passed";
  return "open";
}

export const JOB_STATE_LABELS: Record<JobState, string> = {
  draft: "Draft",
  open: "Open",
  deadline_passed: "Deadline passed",
  ended: "Ended",
  closed: "Closed",
};

/** "2026-12-07" and "2027-02-28" -> "7 Dec 2026 to 28 Feb 2027"; same day -> one date. */
export function dateText(day: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!m) return day;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${Number(m[3])} ${months[Number(m[2]) - 1]} ${m[1]}`;
}

export function dateRangeText(start: string, end: string): string {
  if (!end || start === end) return dateText(start);
  return `${dateText(start)} to ${dateText(end)}`;
}

/** What the apply area should show for a student. */
export function applyState(
  job: Pick<JobCard, "verified_only" | "my_application"> & { can_apply?: boolean; why_not?: string },
  studentStatus: StudentStatus | undefined,
): { show: "form" | "applied" | "blocked"; message: string } {
  const mine = job.my_application;
  if (mine && isActiveApplication(mine.status)) return { show: "applied", message: `You applied. Status: ${mine.status_label}.` };
  if (job.can_apply === false) return { show: "blocked", message: job.why_not || "You cannot apply for this job." };
  if (studentStatus && !["pending_documents", "under_review", "approved"].includes(studentStatus)) {
    return { show: "blocked", message: "Your account cannot apply for jobs right now." };
  }
  if (job.verified_only && studentStatus !== "approved") return { show: "blocked", message: "Only verified students can apply for this job." };
  return { show: "form", message: "" };
}

/** The query string for the job search ("" when there are no filters). Empty values are left out; page 1 is left out. */
export function jobSearchQuery(f: { q?: string; region?: string; work_type?: string; starts_after?: string; starts_before?: string; page?: number }): string {
  const p = new URLSearchParams();
  if (f.q?.trim()) p.set("q", f.q.trim());
  if (f.region) p.set("region", f.region);
  if (f.work_type) p.set("work_type", f.work_type);
  if (f.starts_after) p.set("starts_after", f.starts_after);
  if (f.starts_before) p.set("starts_before", f.starts_before);
  if (f.page && f.page > 1) p.set("page", String(f.page));
  const text = p.toString();
  return text ? `?${text}` : "";
}

/** A quick check before staff save a job. "" means fine. */
export function jobProblem(j: { title: string; farm: string; start_date: string; end_date: string; workers_required: string | number; application_deadline: string }): string {
  if (!j.farm) return "Choose the farm.";
  if (!j.title.trim()) return "Enter a title.";
  if (!j.start_date || !j.end_date) return "Enter the start and end date.";
  if (j.end_date < j.start_date) return "The end date must be on or after the start date.";
  const n = Number(j.workers_required);
  if (!Number.isInteger(n) || n < 1 || n > 500) return "Workers needed must be a whole number from 1 to 500.";
  if (j.application_deadline && j.application_deadline > j.end_date) return "The application deadline must be on or before the end date.";
  return "";
}

/** Lists from the API may come as an array or as a page ({results}). */
export function listOf<T>(data: T[] | { results: T[] } | null | undefined): T[] {
  if (!data) return [];
  return Array.isArray(data) ? data : data.results ?? [];
}

/* ---- Drivers and vehicles (task F.4) ---- */

export const DRIVER_NOTICE = "FarmConnect checks documents but does not guarantee any driver or car. Drivers are responsible for their licence, WoF, registration and insurance.";
export const FULL_LICENCE_TEXT = "I hold a full New Zealand car licence (class 1)";
export const REMIND_DAYS = 30;

export const DRIVER_LABELS: Record<DriverStatus, string> = {
  draft: "Licence photo needed",
  under_review: "Being checked",
  approved: "Approved driver",
  rejected: "Not accepted",
  suspended: "Suspended",
  expired: "Licence expired",
};

export const VEHICLE_LABELS: Record<VehicleStatus, string> = {
  under_review: "Being checked",
  approved: "Approved",
  rejected: "Not accepted",
  expired: "Expired",
  retired: "No longer used",
};

export function driverTone(status: DriverStatus): "ok" | "needs" | "" {
  if (status === "approved") return "ok";
  if (status === "draft") return "";
  return "needs";
}

export function vehicleTone(status: VehicleStatus): "ok" | "needs" | "" {
  if (status === "approved") return "ok";
  if (status === "retired") return "";
  return "needs";
}

/** "ab 123 456" -> "AB123456". */
export function normaliseLicence(value: string): string {
  return value.replace(/\s+/g, "").toUpperCase();
}

/** An NZ licence number is two letters and six digits (for example AB123456). "" means fine. */
export function licenceProblem(value: string): string {
  const v = normaliseLicence(value);
  if (!v) return "Enter your licence number.";
  if (!/^[A-Z]{2}[0-9]{6}$/.test(v)) return "Enter the licence number as two letters and six numbers, for example AB123456.";
  return "";
}

/** "abc 123" -> "ABC123". */
export function normalisePlate(value: string): string {
  return value.replace(/\s+/g, "").toUpperCase();
}

/** An NZ plate has 1 to 6 letters or numbers. "" means fine. */
export function plateProblem(value: string): string {
  const v = normalisePlate(value);
  if (!v) return "Enter the registration (number plate).";
  if (!/^[A-Z0-9]{1,6}$/.test(v)) return "Enter the number plate as 1 to 6 letters or numbers, for example ABC123.";
  return "";
}

function dayNumber(day: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  return m ? Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) / 86_400_000 : null;
}

/** Whole days from `day` to `date` (negative when it has passed); null for a missing or bad date. */
export function daysUntil(date: string | null | undefined, day: string): number | null {
  if (!date) return null;
  const a = dayNumber(date);
  const b = dayNumber(day);
  return a === null || b === null ? null : a - b;
}

/** "expired" after the date, "soon" within 30 days (the reminder), else "ok". */
export function expiryLevel(date: string | null | undefined, day: string): "expired" | "soon" | "ok" | "" {
  const d = daysUntil(date, day);
  if (d === null) return "";
  if (d < 0) return "expired";
  if (d <= REMIND_DAYS) return "soon";
  return "ok";
}

/** "Expired on 1 Dec 2026", "Expires today", "Expires in 1 day (4 Dec 2026)", "Expires 3 Jan 2028". */
export function expiryText(date: string | null | undefined, day: string): string {
  const d = daysUntil(date, day);
  if (d === null || !date) return "Not known yet";
  if (d < 0) return `Expired on ${dateText(date)}`;
  if (d === 0) return "Expires today";
  if (d <= REMIND_DAYS) return `Expires in ${d} day${d === 1 ? "" : "s"} (${dateText(date)})`;
  return `Expires ${dateText(date)}`;
}

export interface VehicleForm {
  make: string;
  model: string;
  year: string;
  colour: string;
  registration: string;
  passenger_seats: string;
  rego_expires: string;
  wof_expires: string;
  insured: boolean;
}

/** A quick check before a driver saves a car. "" means fine. */
export function vehicleProblem(v: VehicleForm, day: string, thisYear: number): string {
  if (!v.make.trim() || !v.model.trim()) return "Enter the make and model.";
  const year = Number(v.year);
  if (!Number.isInteger(year) || year < 1985 || year > thisYear + 1) return `Enter the year the car was made (1985 to ${thisYear + 1}).`;
  if (!v.colour.trim()) return "Enter the colour.";
  const plate = plateProblem(v.registration);
  if (plate) return plate;
  const seats = Number(v.passenger_seats);
  if (!Number.isInteger(seats) || seats < 1 || seats > 7) return "Passenger seats must be a whole number from 1 to 7 (not counting the driver).";
  if (!v.rego_expires || !v.wof_expires) return "Enter when the registration and the WoF expire.";
  if (v.rego_expires <= day) return "The registration must not have expired. Renew it first.";
  if (v.wof_expires <= day) return "The WoF must not have expired. Get a new WoF first.";
  if (!v.insured) return "Tick that the car has current insurance.";
  return "";
}

/** The driver can change their licence details and cars unless suspended or not accepted. */
export function canChangeDriving(status: DriverStatus): boolean {
  return status !== "suspended" && status !== "rejected";
}

/** A new licence photo can be sent unless one is waiting, or the driver is suspended. */
export function canUploadLicence(status: DriverStatus, doc: Pick<DriverLicenceDocument, "status"> | null): boolean {
  if (status === "suspended") return false;
  return !doc || doc.status !== "under_review";
}

export type DriverAction = "approve" | "reject" | "suspend" | "reinstate";

/** Which buttons staff see for a driver. */
export function staffDriverActions(status: DriverStatus): DriverAction[] {
  switch (status) {
    case "under_review": return ["approve", "reject", "suspend"];
    case "approved":
    case "expired":
    case "draft": return ["suspend"];
    case "suspended": return ["reinstate"];
    default: return [];
  }
}

/** Staff decide on a car only while it is being checked. */
export function staffVehicleActions(status: VehicleStatus): ("approve" | "reject")[] {
  return status === "under_review" ? ["approve", "reject"] : [];
}

/** "Toyota Corolla 2015, silver". */
export function vehicleName(v: { make: string; model: string; year: number; colour: string }): string {
  return `${v.make} ${v.model} ${v.year}, ${v.colour.toLowerCase()}`;
}
