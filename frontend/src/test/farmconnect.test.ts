import { describe, expect, it } from "vitest";

import {
  activeOn, byWeekday, canUpload, exceptionProblem, fieldErrors, fileProblem, fileSize, flaggedCount, hhmm, hoursProblem, hoursText,
  MAX_FILE_BYTES, minutes, nextStep, slotHours, slotProblem, today, tone, weeklyTotal,
} from "../farmconnect";
import type { StudentDocument } from "../types";

const doc = (status: StudentDocument["status"], reason = "") => ({ status, reason }) as StudentDocument;

describe("FarmConnect helpers", () => {
  it("checks files before uploading", () => {
    expect(fileProblem({ name: "id.png", size: 100, type: "image/png" })).toBe("");
    expect(fileProblem({ name: "ID.JPEG", size: 100, type: "image/jpeg" })).toBe("");
    expect(fileProblem({ name: "id.pdf", size: 100, type: "" })).toBe("");
    expect(fileProblem({ name: "id.gif", size: 100, type: "image/gif" })).toMatch(/PDF, JPG or PNG/);
    expect(fileProblem({ name: "id", size: 100, type: "" })).toMatch(/PDF, JPG or PNG/);
    expect(fileProblem({ name: "id.png", size: 100, type: "application/pdf" })).toMatch(/does not match/);
    expect(fileProblem({ name: "id.png", size: 0, type: "image/png" })).toMatch(/empty/);
    expect(fileProblem({ name: "id.png", size: MAX_FILE_BYTES, type: "image/png" })).toBe("");
    expect(fileProblem({ name: "id.png", size: MAX_FILE_BYTES + 1, type: "image/png" })).toMatch(/5 MB/);
  });

  it("says the next step", () => {
    expect(nextStep({ status: "pending_documents", status_reason: "", documents: [] })).toMatch(/Upload a photo/);
    expect(nextStep({ status: "pending_documents", status_reason: "", documents: [doc("rejected", "Blurry")] })).toMatch(/not accepted \(Blurry\)/);
    expect(nextStep({ status: "suspended", status_reason: "Spam", documents: [] })).toBe("Your account is suspended: Spam");
    expect(nextStep({ status: "rejected", status_reason: "Not a student", documents: [] })).toMatch(/not eligible: Not a student/);
    expect(nextStep({ status: "closed", status_reason: "", documents: [] })).toMatch(/closed/);
  });

  it("allows an upload only when nothing is being checked", () => {
    expect(canUpload({ status: "pending_documents", documents: [] })).toBe(true);
    expect(canUpload({ status: "approved", documents: [doc("approved")] })).toBe(true);
    expect(canUpload({ status: "expired", documents: [] })).toBe(true);
    expect(canUpload({ status: "under_review", documents: [doc("under_review")] })).toBe(false);
    expect(canUpload({ status: "approved", documents: [doc("under_review")] })).toBe(false);
    expect(canUpload({ status: "pending_email", documents: [] })).toBe(false);
    expect(canUpload({ status: "suspended", documents: [] })).toBe(false);
  });

  it("colours and sizes", () => {
    expect(tone("approved")).toBe("ok");
    expect(tone("under_review")).toBe("needs");
    expect(tone("pending_email")).toBe("");
    expect(fileSize(512)).toBe("512 B");
    expect(fileSize(1536)).toBe("1.5 KB");
    expect(fileSize(2_400_000)).toBe("2.3 MB");
  });
});

const slot = (weekday: number, start_time: string, end_time: string, extra: Partial<{ id: string; effective_from: string | null; effective_until: string | null }> = {}) =>
  ({ weekday, start_time, end_time, effective_from: null, effective_until: null, ...extra });

describe("FarmConnect availability and hours (F.2)", () => {
  it("reads times", () => {
    expect(minutes("00:00")).toBe(0);
    expect(minutes("07:30")).toBe(450);
    expect(minutes("23:59:00")).toBe(1439);
    expect(minutes("24:00")).toBeNull();
    expect(minutes("12:60")).toBeNull();
    expect(minutes("7:30")).toBeNull();
    expect(minutes("")).toBeNull();
  });

  it("counts slot hours", () => {
    expect(slotHours("08:00", "12:30")).toBe(4.5);
    expect(slotHours("08:00", "08:15")).toBe(0.25);
    expect(slotHours("12:00", "12:00")).toBe(0);
    expect(slotHours("13:00", "12:00")).toBe(0);
    expect(slotHours("bad", "12:00")).toBe(0);
  });

  it("knows when a slot is in use", () => {
    expect(activeOn(slot(0, "08:00", "12:00"), "2026-12-02")).toBe(true);
    expect(activeOn(slot(0, "08:00", "12:00", { effective_from: "2026-12-02" }), "2026-12-02")).toBe(true);
    expect(activeOn(slot(0, "08:00", "12:00", { effective_from: "2026-12-03" }), "2026-12-02")).toBe(false);
    expect(activeOn(slot(0, "08:00", "12:00", { effective_until: "2026-12-02" }), "2026-12-02")).toBe(true);
    expect(activeOn(slot(0, "08:00", "12:00", { effective_until: "2026-12-01" }), "2026-12-02")).toBe(false);
  });

  it("adds up the week, skipping slots not in use", () => {
    const slots = [slot(0, "08:00", "12:00"), slot(2, "13:00", "17:30"), slot(4, "08:00", "16:00", { effective_from: "2027-01-01" })];
    expect(weeklyTotal(slots, "2026-12-02")).toBe(8.5);
    expect(weeklyTotal(slots, "2027-01-04")).toBe(16.5);
    expect(weeklyTotal([], "2026-12-02")).toBe(0);
  });

  it("checks a slot before saving", () => {
    const others = [slot(0, "08:00", "12:00", { id: "a" })];
    expect(slotProblem(slot(0, "12:00", "15:00"), others)).toBe("");
    expect(slotProblem(slot(1, "09:00", "10:00"), others)).toBe("");
    expect(slotProblem(slot(0, "11:59", "15:00"), others)).toMatch(/overlaps your Monday time 08:00–12:00/);
    expect(slotProblem(slot(0, "06:00", "08:01"), others)).toMatch(/overlaps/);
    expect(slotProblem(slot(0, "06:00", "08:00"), others)).toBe("");
    expect(slotProblem(slot(0, "09:00", "10:00", { id: "a" }), others)).toBe("");
    expect(slotProblem(slot(0, "", "10:00"), others)).toMatch(/start and end/);
    expect(slotProblem(slot(0, "10:00", "10:00"), [])).toMatch(/after the start/);
    expect(slotProblem(slot(0, "10:00", "11:00", { effective_from: "2026-12-10", effective_until: "2026-12-01" }), [])).toMatch(/last date/);
    expect(slotProblem(slot(0, "10:00", "11:00", { effective_from: "2026-12-10", effective_until: "2026-12-10" }), [])).toBe("");
  });

  it("allows the same time when the dates do not meet", () => {
    const others = [slot(0, "08:00", "12:00", { id: "a", effective_until: "2026-12-31" })];
    expect(slotProblem(slot(0, "09:00", "10:00", { effective_from: "2027-01-01" }), others)).toBe("");
    expect(slotProblem(slot(0, "09:00", "10:00", { effective_from: "2026-12-31" }), others)).toMatch(/overlaps/);
    const later = [slot(0, "08:00", "12:00", { id: "b", effective_from: "2027-02-01" })];
    expect(slotProblem(slot(0, "09:00", "10:00", { effective_until: "2027-01-31" }), later)).toBe("");
    expect(slotProblem(slot(0, "09:00", "10:00", { effective_until: "2027-02-01" }), later)).toMatch(/overlaps/);
  });

  it("groups slots Monday to Sunday, sorted by start", () => {
    const groups = byWeekday([slot(6, "09:00", "10:00"), slot(0, "13:00", "14:00"), slot(0, "08:00", "09:00")]);
    expect(groups.map((g) => g.day)).toEqual(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]);
    expect(groups[0].slots.map((s) => s.start_time)).toEqual(["08:00", "13:00"]);
    expect(groups[6].slots).toHaveLength(1);
    expect(groups[1].slots).toHaveLength(0);
  });

  it("checks a date change", () => {
    const base = { start_date: "2026-12-10", end_date: "2026-12-12", kind: "unavailable" as const, start_time: null, end_time: null };
    expect(exceptionProblem(base)).toBe("");
    expect(exceptionProblem({ ...base, end_date: "" })).toMatch(/first and last/);
    expect(exceptionProblem({ ...base, end_date: "2026-12-09" })).toMatch(/on or after/);
    expect(exceptionProblem({ ...base, end_date: "2027-04-09" })).toBe("");
    expect(exceptionProblem({ ...base, end_date: "2027-04-10" })).toMatch(/120 days/);
    expect(exceptionProblem({ ...base, start_time: "09:00" })).toMatch(/both times/);
    expect(exceptionProblem({ ...base, kind: "available" })).toMatch(/times you are free/);
    expect(exceptionProblem({ ...base, kind: "available", start_time: "09:00", end_time: "12:00" })).toBe("");
    expect(exceptionProblem({ ...base, start_time: "12:00", end_time: "09:00" })).toMatch(/after the start/);
  });

  it("shows hours simply", () => {
    expect(hoursText("8.00")).toBe("8");
    expect(hoursText("7.50")).toBe("7.5");
    expect(hoursText("7.25")).toBe("7.25");
    expect(hoursText(0)).toBe("0");
    expect(hoursText(null)).toBe("–");
    expect(hoursText("")).toBe("–");
    expect(hoursText("abc")).toBe("–");
    expect(hhmm("08:30:00")).toBe("08:30");
    expect(hhmm(null)).toBe("");
  });

  it("checks an hours entry before staff save it", () => {
    const ok = { date: "2026-12-01", scheduled_hours: "8", actual_hours: "7.75" };
    expect(hoursProblem(ok)).toBe("");
    expect(hoursProblem({ ...ok, date: "" })).toMatch(/date/);
    expect(hoursProblem({ ...ok, scheduled_hours: "", actual_hours: " " })).toMatch(/or both/);
    expect(hoursProblem({ ...ok, scheduled_hours: "" })).toBe("");
    expect(hoursProblem({ ...ok, scheduled_hours: "24" })).toBe("");
    expect(hoursProblem({ ...ok, scheduled_hours: "24.25" })).toMatch(/Scheduled hours must be between 0 and 24/);
    expect(hoursProblem({ ...ok, actual_hours: "-1" })).toMatch(/Actual hours must be between/);
    expect(hoursProblem({ ...ok, actual_hours: "x" })).toMatch(/Actual hours must be between/);
    expect(hoursProblem({ ...ok, actual_hours: "7.3" })).toMatch(/quarter hours/);
    expect(hoursProblem({ ...ok, actual_hours: "0" })).toBe("");
  });

  it("reads field errors in both styles", () => {
    expect(fieldErrors({ detail: "Bad.", fields: { end_time: "Too early." } })).toEqual({ end_time: "Too early." });
    expect(fieldErrors({ end_time: ["Too early.", "Really."], detail: "x", code: "y" })).toEqual({ end_time: "Too early. Really." });
    expect(fieldErrors(null)).toEqual({});
    expect(fieldErrors("text")).toEqual({});
  });

  it("counts flags and gives today's local date", () => {
    expect(flaggedCount([{ flagged: true }, { flagged: false }, { flagged: true }])).toBe(2);
    expect(today(new Date(2026, 0, 5, 23, 30))).toBe("2026-01-05");
  });
});

/* ---- Farms, jobs and applications (task F.3) ---- */
import {
  applicationTone, applyState, canWithdraw, dateRangeText, dateText, isActiveApplication, jobProblem, jobSearchQuery, jobState,
  listOf, staffMoves, STAFF_MOVES,
} from "../farmconnect";
import type { ApplicationStatus } from "../types";

describe("FarmConnect jobs (F.3)", () => {
  const job = (status: "draft" | "published" | "closed", end_date: string, application_deadline: string | null = null) => ({ status, end_date, application_deadline });

  it("works out where a job is in its life", () => {
    expect(jobState(job("draft", "2027-01-01"), "2026-12-02")).toBe("draft");
    expect(jobState(job("closed", "2027-01-01"), "2026-12-02")).toBe("closed");
    expect(jobState(job("published", "2027-01-01"), "2026-12-02")).toBe("open");
    expect(jobState(job("published", "2026-12-02"), "2026-12-02")).toBe("open"); // the last day still counts
    expect(jobState(job("published", "2026-12-01"), "2026-12-02")).toBe("ended");
    expect(jobState(job("published", "2027-01-01", "2026-12-02"), "2026-12-02")).toBe("open"); // deadline day still counts
    expect(jobState(job("published", "2027-01-01", "2026-12-01"), "2026-12-02")).toBe("deadline_passed");
    expect(jobState(job("published", "2026-12-01", "2026-11-30"), "2026-12-02")).toBe("ended"); // ended wins over deadline
    expect(jobState(job("draft", "2026-01-01"), "2026-12-02")).toBe("draft");
  });

  it("allows only the staff moves the server allows", () => {
    expect(staffMoves("applied")).toEqual(["under_review", "shortlisted", "rejected"]);
    expect(staffMoves("under_review")).toEqual(["shortlisted", "accepted", "rejected"]);
    expect(staffMoves("shortlisted")).toEqual(["accepted", "rejected"]);
    expect(staffMoves("accepted")).toEqual(["completed", "rejected"]);
    for (const end of ["rejected", "withdrawn", "completed"] as ApplicationStatus[]) expect(staffMoves(end)).toEqual([]);
    expect(staffMoves("applied")).not.toContain("accepted");
    expect(Object.keys(STAFF_MOVES)).toHaveLength(7);
  });

  it("knows which applications still count and which can be withdrawn", () => {
    expect(isActiveApplication("applied")).toBe(true);
    expect(isActiveApplication("accepted")).toBe(true);
    expect(isActiveApplication("completed")).toBe(true);
    expect(isActiveApplication("rejected")).toBe(false);
    expect(isActiveApplication("withdrawn")).toBe(false);
    expect(["applied", "under_review", "shortlisted"].every((s) => canWithdraw(s as ApplicationStatus))).toBe(true);
    expect(["accepted", "rejected", "withdrawn", "completed"].some((s) => canWithdraw(s as ApplicationStatus))).toBe(false);
    expect(applicationTone("accepted")).toBe("ok");
    expect(applicationTone("completed")).toBe("ok");
    expect(applicationTone("rejected")).toBe("needs");
    expect(applicationTone("shortlisted")).toBe("");
  });

  it("decides what the apply area shows", () => {
    const open = { verified_only: false, my_application: null };
    const restricted = { verified_only: true, my_application: null };
    expect(applyState(open, "under_review").show).toBe("form");
    expect(applyState(open, "pending_documents").show).toBe("form");
    expect(applyState(restricted, "approved").show).toBe("form");
    expect(applyState(restricted, "under_review")).toEqual({ show: "blocked", message: "Only verified students can apply for this job." });
    expect(applyState(open, "suspended").show).toBe("blocked");
    expect(applyState(open, "expired").show).toBe("blocked");
    expect(applyState({ ...open, can_apply: false, why_not: "This job is no longer taking applications." }, "approved"))
      .toEqual({ show: "blocked", message: "This job is no longer taking applications." });
    const mine = { verified_only: true, my_application: { id: "a", status: "shortlisted" as const, status_label: "Shortlisted" } };
    expect(applyState(mine, "approved")).toEqual({ show: "applied", message: "You applied. Status: Shortlisted." });
    // After a withdrawn or rejected application the student may apply again.
    const again = { verified_only: false, my_application: { id: "a", status: "withdrawn" as const, status_label: "Withdrawn" } };
    expect(applyState(again, "approved").show).toBe("form");
  });

  it("builds the search query", () => {
    expect(jobSearchQuery({})).toBe("");
    expect(jobSearchQuery({ q: "  kiwi ", page: 1 })).toBe("?q=kiwi");
    expect(jobSearchQuery({ q: "   " })).toBe("");
    expect(jobSearchQuery({ region: "3", work_type: "picking", starts_after: "2026-12-01", starts_before: "2027-01-31", page: 2 }))
      .toBe("?region=3&work_type=picking&starts_after=2026-12-01&starts_before=2027-01-31&page=2");
    expect(jobSearchQuery({ q: "a&b" })).toBe("?q=a%26b");
  });

  it("writes dates in plain words", () => {
    expect(dateText("2026-12-07")).toBe("7 Dec 2026");
    expect(dateText("2027-01-31")).toBe("31 Jan 2027");
    expect(dateText("soon")).toBe("soon");
    expect(dateRangeText("2026-12-07", "2027-02-28")).toBe("7 Dec 2026 to 28 Feb 2027");
    expect(dateRangeText("2026-12-07", "2026-12-07")).toBe("7 Dec 2026");
  });

  it("checks a job before staff save it", () => {
    const ok = { farm: "f", title: "Picking", start_date: "2026-12-07", end_date: "2027-01-31", workers_required: "5", application_deadline: "" };
    expect(jobProblem(ok)).toBe("");
    expect(jobProblem({ ...ok, farm: "" })).toMatch(/farm/);
    expect(jobProblem({ ...ok, title: "  " })).toMatch(/title/);
    expect(jobProblem({ ...ok, end_date: "2026-12-06" })).toMatch(/end date/);
    expect(jobProblem({ ...ok, end_date: "2026-12-07" })).toBe("");
    expect(jobProblem({ ...ok, workers_required: "0" })).toMatch(/1 to 500/);
    expect(jobProblem({ ...ok, workers_required: "501" })).toMatch(/1 to 500/);
    expect(jobProblem({ ...ok, workers_required: "500" })).toBe("");
    expect(jobProblem({ ...ok, workers_required: "2.5" })).toMatch(/whole number/);
    expect(jobProblem({ ...ok, application_deadline: "2027-02-01" })).toMatch(/deadline/);
    expect(jobProblem({ ...ok, application_deadline: "2027-01-31" })).toBe("");
  });

  it("reads lists as arrays or pages", () => {
    expect(listOf([1, 2])).toEqual([1, 2]);
    expect(listOf({ results: [3] })).toEqual([3]);
    expect(listOf(null)).toEqual([]);
  });
});

import {
  canChangeDriving, canUploadLicence, daysUntil, DRIVER_LABELS, driverTone, expiryLevel, expiryText, licenceProblem,
  normaliseLicence, normalisePlate, plateProblem, staffDriverActions, staffVehicleActions, studentIdDocuments, vehicleName,
  vehicleProblem, vehicleTone, type VehicleForm,
} from "../farmconnect";

describe("FarmConnect drivers and cars (F.4)", () => {
  const day = "2026-12-03";

  it("checks NZ licence numbers", () => {
    expect(normaliseLicence(" ab 123 456 ")).toBe("AB123456");
    expect(licenceProblem("AB123456")).toBe("");
    expect(licenceProblem("ab123456")).toBe("");
    expect(licenceProblem("")).toMatch(/Enter your licence number/);
    expect(licenceProblem("A1234567")).toMatch(/two letters and six numbers/);
    expect(licenceProblem("AB12345")).toMatch(/two letters/);
    expect(licenceProblem("AB1234567")).toMatch(/two letters/);
    expect(licenceProblem("ABC12345")).toMatch(/two letters/);
  });

  it("checks NZ number plates", () => {
    expect(normalisePlate("abc 123")).toBe("ABC123");
    expect(plateProblem("ABC123")).toBe("");
    expect(plateProblem("A")).toBe("");
    expect(plateProblem("")).toMatch(/Enter the registration/);
    expect(plateProblem("ABCD123")).toMatch(/1 to 6/);
    expect(plateProblem("AB-12")).toMatch(/1 to 6/);
  });

  it("counts days to an expiry date", () => {
    expect(daysUntil("2026-12-03", day)).toBe(0);
    expect(daysUntil("2027-01-02", day)).toBe(30);
    expect(daysUntil("2026-12-02", day)).toBe(-1);
    expect(daysUntil("2027-12-03", day)).toBe(365);
    expect(daysUntil(null, day)).toBeNull();
    expect(daysUntil("soon", day)).toBeNull();
  });

  it("warns 30 days before expiry", () => {
    expect(expiryLevel("2026-12-02", day)).toBe("expired");
    expect(expiryLevel("2026-12-03", day)).toBe("soon");
    expect(expiryLevel("2027-01-02", day)).toBe("soon");
    expect(expiryLevel("2027-01-03", day)).toBe("ok");
    expect(expiryLevel(null, day)).toBe("");
    expect(expiryText("2026-12-01", day)).toBe("Expired on 1 Dec 2026");
    expect(expiryText("2026-12-03", day)).toBe("Expires today");
    expect(expiryText("2026-12-04", day)).toBe("Expires in 1 day (4 Dec 2026)");
    expect(expiryText("2027-01-02", day)).toBe("Expires in 30 days (2 Jan 2027)");
    expect(expiryText("2027-01-03", day)).toBe("Expires 3 Jan 2027");
    expect(expiryText(null, day)).toBe("Not known yet");
  });

  it("checks a car before saving", () => {
    const ok: VehicleForm = {
      make: "Toyota", model: "Corolla", year: "2015", colour: "Silver", registration: "abc 123", passenger_seats: "4",
      rego_expires: "2027-05-01", wof_expires: "2027-03-01", insured: true,
    };
    expect(vehicleProblem(ok, day, 2026)).toBe("");
    expect(vehicleProblem({ ...ok, make: " " }, day, 2026)).toMatch(/make and model/);
    expect(vehicleProblem({ ...ok, model: "" }, day, 2026)).toMatch(/make and model/);
    expect(vehicleProblem({ ...ok, year: "1984" }, day, 2026)).toMatch(/1985 to 2027/);
    expect(vehicleProblem({ ...ok, year: "1985" }, day, 2026)).toBe("");
    expect(vehicleProblem({ ...ok, year: "2027" }, day, 2026)).toBe("");
    expect(vehicleProblem({ ...ok, year: "2028" }, day, 2026)).toMatch(/year/);
    expect(vehicleProblem({ ...ok, colour: "" }, day, 2026)).toMatch(/colour/);
    expect(vehicleProblem({ ...ok, registration: "TOOLONG1" }, day, 2026)).toMatch(/number plate/);
    expect(vehicleProblem({ ...ok, passenger_seats: "0" }, day, 2026)).toMatch(/1 to 7/);
    expect(vehicleProblem({ ...ok, passenger_seats: "8" }, day, 2026)).toMatch(/1 to 7/);
    expect(vehicleProblem({ ...ok, passenger_seats: "7" }, day, 2026)).toBe("");
    expect(vehicleProblem({ ...ok, passenger_seats: "1" }, day, 2026)).toBe("");
    expect(vehicleProblem({ ...ok, passenger_seats: "2.5" }, day, 2026)).toMatch(/whole number/);
    expect(vehicleProblem({ ...ok, wof_expires: "" }, day, 2026)).toMatch(/registration and the WoF/);
    expect(vehicleProblem({ ...ok, rego_expires: day }, day, 2026)).toMatch(/registration must not have expired/);
    expect(vehicleProblem({ ...ok, wof_expires: day }, day, 2026)).toMatch(/WoF must not have expired/);
    expect(vehicleProblem({ ...ok, wof_expires: "2026-12-04" }, day, 2026)).toBe("");
    expect(vehicleProblem({ ...ok, insured: false }, day, 2026)).toMatch(/insurance/);
  });

  it("shows the right staff buttons", () => {
    expect(staffDriverActions("under_review")).toEqual(["approve", "reject", "suspend"]);
    expect(staffDriverActions("approved")).toEqual(["suspend"]);
    expect(staffDriverActions("expired")).toEqual(["suspend"]);
    expect(staffDriverActions("draft")).toEqual(["suspend"]);
    expect(staffDriverActions("suspended")).toEqual(["reinstate"]);
    expect(staffDriverActions("rejected")).toEqual([]);
    expect(staffVehicleActions("under_review")).toEqual(["approve", "reject"]);
    for (const s of ["approved", "rejected", "expired", "retired"] as const) expect(staffVehicleActions(s)).toEqual([]);
  });

  it("knows what a driver can change", () => {
    expect(canChangeDriving("approved")).toBe(true);
    expect(canChangeDriving("draft")).toBe(true);
    expect(canChangeDriving("expired")).toBe(true);
    expect(canChangeDriving("suspended")).toBe(false);
    expect(canChangeDriving("rejected")).toBe(false);
    expect(canUploadLicence("draft", null)).toBe(true);
    expect(canUploadLicence("approved", { status: "approved" })).toBe(true);
    expect(canUploadLicence("rejected", { status: "rejected" })).toBe(true);
    expect(canUploadLicence("under_review", { status: "under_review" })).toBe(false);
    expect(canUploadLicence("suspended", null)).toBe(false);
  });

  it("labels and colours", () => {
    expect(DRIVER_LABELS.approved).toBe("Approved driver");
    expect(driverTone("approved")).toBe("ok");
    expect(driverTone("draft")).toBe("");
    expect(driverTone("expired")).toBe("needs");
    expect(vehicleTone("approved")).toBe("ok");
    expect(vehicleTone("retired")).toBe("");
    expect(vehicleTone("under_review")).toBe("needs");
    expect(vehicleName({ make: "Toyota", model: "Corolla", year: 2015, colour: "Silver" })).toBe("Toyota Corolla 2015, silver");
  });

  it("keeps licence photos out of the student ID steps", () => {
    const docs = [{ kind: "student_id", status: "approved" }, { kind: "driver_licence", status: "under_review" }];
    expect(studentIdDocuments(docs)).toEqual([docs[0]]);
    const profile = { status: "approved" as const, documents: docs as unknown as StudentDocument[] };
    expect(canUpload(profile)).toBe(true);
    expect(nextStep({ ...profile, status: "pending_documents", status_reason: "",
      documents: [{ kind: "driver_licence", status: "rejected", reason: "Blurry" }] as unknown as StudentDocument[] })).toMatch(/Upload a photo/);
  });
});
