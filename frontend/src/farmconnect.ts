/** Helpers for the FarmConnect pages (task F.1). */
import type {
  ApplicationStatus, AvailabilityException, AvailabilitySlot, DriverLicenceDocument, DriverStatus, FarmCategory, FarmStatus,
  BookingStatus, HoursRecord, JobCard, JobStatus, PaymentMethod, PaymentStatus, StudentProfile, StudentStatus, TripStatus,
  VehicleStatus, WorkType,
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

/* ---------- Carpool trips and seat bookings (task F.5) ---------- */

export const RIDES_NOTICE = "FarmConnect does not handle money or guarantee any ride. Agree the share with the driver and travel safely.";
export const SHARE_NOTE = "per seat, agreed between you and the driver; FarmConnect does not handle money";
export const NZ_ZONE = "Pacific/Auckland";
export const LATE_CANCEL_HOURS = 12;
export const MAX_SEATS_PER_REQUEST = 3;

export const TRIP_LABELS: Record<TripStatus, string> = {
  published: "Published",
  cancelled: "Cancelled",
  completed: "Completed",
};

export const BOOKING_LABELS: Record<BookingStatus, string> = {
  pending: "Waiting for the driver",
  accepted: "Accepted",
  rejected: "Not accepted",
  cancelled: "Cancelled",
  completed: "Completed",
  no_show: "Did not come",
};

export const PAYMENT_LABELS: Record<PaymentStatus, string> = {
  not_needed: "Free ride",
  not_paid: "Not paid yet",
  paid: "Paid",
};

export const PAYMENT_METHODS: { value: Exclude<PaymentMethod, "">; label: string }[] = [
  { value: "cash", label: "Cash" },
  { value: "bank_transfer", label: "Bank transfer" },
  { value: "other", label: "Other way" },
];

export function bookingTone(status: BookingStatus): "ok" | "needs" | "" {
  if (status === "accepted" || status === "completed") return "ok";
  if (status === "pending") return "needs";
  return "";
}

export function tripTone(status: TripStatus): "ok" | "" {
  return status === "published" ? "ok" : "";
}

/** The parts of an instant in New Zealand time. */
function nzParts(at: Date): Record<string, number> {
  const parts = new Intl.DateTimeFormat("en-NZ", {
    timeZone: NZ_ZONE, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).formatToParts(at);
  const out: Record<string, number> = {};
  for (const p of parts) if (p.type !== "literal") out[p.type] = Number(p.value);
  return out;
}

/** Minutes New Zealand is ahead of UTC at that instant (780 in summer, 720 in winter). */
export function nzOffsetMinutes(at: Date): number {
  const p = nzParts(at);
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
  return Math.round((asUtc - Math.floor(at.getTime() / 1000) * 1000) / 60000);
}

/** A New Zealand date ("2027-01-15") and time ("07:30") as an ISO UTC string. "" when either is missing or wrong. */
export function nzLocalToIso(date: string, time: string): string {
  const d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
  const t = /^(\d{2}):(\d{2})$/.exec(time);
  if (!d || !t) return "";
  const wall = Date.UTC(Number(d[1]), Number(d[2]) - 1, Number(d[3]), Number(t[1]), Number(t[2]));
  // Guess with the offset at the wall time read as UTC, then correct once (handles the daylight saving change).
  let guess = wall - nzOffsetMinutes(new Date(wall)) * 60000;
  guess = wall - nzOffsetMinutes(new Date(guess)) * 60000;
  return new Date(guess).toISOString();
}

/** An ISO instant as a New Zealand date and time for form inputs. */
export function isoToNzLocal(iso: string | null | undefined): { date: string; time: string } {
  if (!iso) return { date: "", time: "" };
  const p = nzParts(new Date(iso));
  const two = (n: number) => String(n).padStart(2, "0");
  return { date: `${p.year}-${two(p.month)}-${two(p.day)}`, time: `${two(p.hour)}:${two(p.minute)}` };
}

/** "Sat 5 Dec 2026, 7:30 am" in New Zealand time. */
export function nzDateTime(iso: string | null | undefined): string {
  if (!iso) return "–";
  return new Intl.DateTimeFormat("en-NZ", {
    timeZone: NZ_ZONE, weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true,
  }).format(new Date(iso)).replace(/\s*([ap])\.?m\.?$/i, (_m, a: string) => ` ${a.toLowerCase()}m`);
}

/** "No seats left", "1 seat left", "3 seats left". */
export function seatsLeftText(n: number): string {
  if (n <= 0) return "No seats left";
  return n === 1 ? "1 seat left" : `${n} seats left`;
}

/** "NZ$25" or "NZ$25.50". */
export function money(value: string | number): string {
  const n = Number(value);
  return Number.isInteger(n) ? `NZ$${n}` : `NZ$${n.toFixed(2)}`;
}

/** "Free", "NZ$25 per seat", or with seats > 1 "NZ$25 per seat (NZ$50 for 2 seats)". */
export function shareText(share: string | null | undefined, seats = 1): string {
  if (share === null || share === undefined || share === "") return "Free";
  const per = `${money(share)} per seat`;
  return seats > 1 ? `${per} (${money(Number(share) * seats)} for ${seats} seats)` : per;
}

/** Cancelling an accepted seat within 12 hours of leaving is a late cancel. */
export function isLateCancel(status: BookingStatus, departsAt: string, now = new Date()): boolean {
  if (status !== "accepted") return false;
  const left = new Date(departsAt).getTime() - now.getTime();
  return left < LATE_CANCEL_HOURS * 3600 * 1000;
}

export function hasDeparted(departsAt: string, now = new Date()): boolean {
  return new Date(departsAt).getTime() <= now.getTime();
}

export type PassengerAction = "cancel" | "payment";

/** What a passenger can do with their booking. */
export function passengerActions(b: { status: BookingStatus; payment_status: PaymentStatus }): PassengerAction[] {
  const out: PassengerAction[] = [];
  if (b.status === "pending" || b.status === "accepted") out.push("cancel");
  if ((b.status === "accepted" || b.status === "completed") && b.payment_status !== "not_needed") out.push("payment");
  return out;
}

export type DriverBookingAction = "decide" | "cancel" | "attendance" | "payment";

/** What a driver can do with a booking on their trip. */
export function driverBookingActions(
  b: { status: BookingStatus; payment_status: PaymentStatus },
  trip: { status: TripStatus; departs_at: string },
  now = new Date(),
): DriverBookingAction[] {
  const out: DriverBookingAction[] = [];
  const departed = hasDeparted(trip.departs_at, now);
  if (b.status === "pending" && trip.status === "published" && !departed) out.push("decide");
  if (b.status === "accepted" && trip.status === "published") out.push("cancel");
  if (trip.status === "completed" && (b.status === "completed" || b.status === "no_show")) out.push("attendance");
  if ((b.status === "accepted" || b.status === "completed") && b.payment_status !== "not_needed") out.push("payment");
  return out;
}

export type DriverTripAction = "edit" | "cancel" | "complete";

/** What a driver can do with their own trip. */
export function driverTripActions(trip: { status: TripStatus; departs_at: string }, now = new Date()): DriverTripAction[] {
  if (trip.status !== "published") return [];
  return hasDeparted(trip.departs_at, now) ? ["complete"] : ["edit", "cancel"];
}

export interface TripForm {
  origin: string;
  destination: string;
  date: string;
  time: string;
  return_date: string;
  return_time: string;
  pickup: string;
  dropoff: string;
  vehicle: string;
  seats: string;
  free: boolean;
  share: string;
  job: string;
  notes: string;
}

/** Quick checks before sending a trip (the server checks again). "" means fine. carSeats is the chosen car's passenger seats. */
export function tripProblem(f: TripForm, carSeats: number | null, now = new Date()): string {
  if (!f.origin || !f.destination) return "Choose where the ride starts and ends.";
  if (f.origin === f.destination) return "The start and end must be different places.";
  const departs = nzLocalToIso(f.date, f.time);
  if (!departs) return "Choose the date and time you leave.";
  if (new Date(departs).getTime() <= now.getTime()) return "The time you leave must be in the future.";
  if (new Date(departs).getTime() - now.getTime() > 60 * 24 * 3600 * 1000) return "You can offer rides up to 60 days ahead.";
  if (f.return_date || f.return_time) {
    const back = nzLocalToIso(f.return_date, f.return_time);
    if (!back) return "Give both the return date and time, or leave both empty.";
    if (new Date(back).getTime() <= new Date(departs).getTime()) return "The return must be after you leave.";
    if (new Date(back).getTime() - new Date(departs).getTime() > 3 * 24 * 3600 * 1000) return "The return must be within 3 days.";
  }
  if (!f.pickup.trim() || !f.dropoff.trim()) return "Say where you pick up and drop off.";
  if (!f.vehicle) return "Choose a car.";
  const seats = Number(f.seats);
  if (!Number.isInteger(seats) || seats < 1) return "Offer at least 1 seat.";
  if (carSeats !== null && seats > carSeats) return `This car has ${carSeats} passenger seat${carSeats === 1 ? "" : "s"}.`;
  if (!f.free) {
    const share = Number(f.share);
    if (f.share.trim() === "" || !Number.isFinite(share) || share <= 0) return "Enter the share per seat, or choose a free ride.";
    if (share > 200) return "The share per seat can be at most NZ$200.";
  }
  return "";
}

/** The query string for the ride search ("" when no filters). */
export function tripSearchQuery(f: { from?: string; to?: string; date?: string; page?: number }): string {
  const q = new URLSearchParams();
  if (f.from) q.set("from", f.from);
  if (f.to) q.set("to", f.to);
  if (f.date) q.set("date", f.date);
  if (f.page && f.page > 1) q.set("page", String(f.page));
  const s = q.toString();
  return s ? `?${s}` : "";
}

/* ---------- Dashboards (task F.8a) ---------- */

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-09-14" (a week start from the server, already NZ time) -> "14 Sep". No time-zone shifting. */
export function weekLabel(isoDate: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoDate);
  if (!m) return isoDate;
  const month = Number(m[2]);
  if (month < 1 || month > 12) return isoDate;
  return `${Number(m[3])} ${MONTHS[month - 1]}`;
}

/** 75 -> "75%", null -> "–" (nothing to measure yet). */
export function percentText(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "–";
  return `${Math.round(Number(value))}%`;
}

/** Always two decimals: "NZ$120.00". */
export function moneyExact(value: string | number): string {
  const n = Number(value);
  return `NZ$${(Number.isFinite(n) ? n : 0).toFixed(2)}`;
}

/** A round top for a chart scale: 0 -> 1, 7 -> 8, 13 -> 15, 230 -> 250. Never below the data. */
export function niceMax(max: number): number {
  if (!Number.isFinite(max) || max <= 0) return 1;
  const pow = Math.pow(10, Math.floor(Math.log10(max)));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) {
    const top = m * pow;
    if (top >= max) return top;
  }
  return 10 * pow;
}

/**
 * Ticks from 0 to a round top with a round step: niceTicks(7) -> [0, 2, 4, 6, 8], niceTicks(25) -> [0, 5, ... 25].
 * With `integer` (counts) the step is a whole number: niceTicks(3, { integer: true }) -> [0, 1, 2, 3].
 */
export function niceTicks(max: number, opts: { integer?: boolean; count?: number } = {}): number[] {
  const integer = !!opts.integer;
  const top = integer ? Math.max(1, niceMax(Math.ceil(Math.max(0, max)))) : niceMax(max);
  const roundStep = (step: number) => {
    const pow = Math.pow(10, Math.floor(Math.log10(step)));
    return [1, 2, 2.5, 5, 10].some((m) => Math.abs(step - m * pow) < 1e-9 * pow);
  };
  const tries = opts.count ? [opts.count] : [4, 5, 3, 2, 1];
  let count = tries[0];
  for (const c of tries) {
    const step = top / c;
    if (integer && !Number.isInteger(step)) continue;
    if (roundStep(step)) { count = c; break; }
  }
  if (integer && !Number.isInteger(top / count)) count = top; // last resort for counts: a tick per whole number
  const step = top / count;
  return Array.from({ length: count + 1 }, (_, i) => Math.round(step * i * 100) / 100);
}

/** Show every n-th x label so labels never overlap: about 44 px per label. */
export function labelEvery(points: number, widthPx: number, minPx = 44): number {
  if (points <= 0) return 1;
  const fit = Math.max(1, Math.floor(widthPx / minPx));
  return Math.max(1, Math.ceil(points / fit));
}

/** Numbers from the server may be decimal strings ("12.50"). */
export function toNumbers(values: (string | number)[]): number[] {
  return values.map((v) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : 0;
  });
}

export function sumCounts(counts: Partial<Record<string, number>>): number {
  return Object.values(counts).reduce<number>((a, b) => a + (b ?? 0), 0);
}

/** Turn a counts object into bars in a fixed order with friendly labels; zero rows are kept so the shape is stable. */
export function countBars<K extends string>(counts: Partial<Record<K, number>>, labels: Record<K, string>): { key: K; label: string; value: number }[] {
  return (Object.keys(labels) as K[]).map((key) => ({ key, label: labels[key], value: counts[key] ?? 0 }));
}

export const STUDENT_STATUS_LABELS: Record<StudentStatus, string> = {
  pending_email: "Email not checked",
  pending_documents: "Waiting for a student ID",
  under_review: "Being checked",
  approved: "Verified",
  rejected: "Not eligible",
  suspended: "Suspended",
  expired: "Expired",
  closed: "Closed",
};

const EXPIRY_NAMES = { licence: "Licence", rego: "Registration (rego)", wof: "WoF" } as const;

/** "WoF runs out on 23 Dec 2026 (in 20 days)", "Licence ran out 3 days ago". */
export function nextExpiryText(next: { what: "licence" | "rego" | "wof"; date: string; days: number }): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(next.date);
  const when = m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : next.date;
  const name = EXPIRY_NAMES[next.what];
  if (next.days < 0) return `${name} ran out on ${when} (${-next.days} day${next.days === -1 ? "" : "s"} ago)`;
  if (next.days === 0) return `${name} runs out today (${when})`;
  return `${name} runs out on ${when} (in ${next.days} day${next.days === 1 ? "" : "s"})`;
}
