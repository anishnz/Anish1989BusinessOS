import { describe, expect, it } from "vitest";

import {
  activeOn, byWeekday, canUpload, exceptionProblem, fieldErrors, fileProblem, fileSize, flaggedCount, hhmm, hoursProblem, hoursText,
  MAX_FILE_BYTES, minutes, nextStep, slotHours, slotProblem, today, tone, weeklyTotal,
} from "../farmconnect";
import {
  BOOKING_LABELS, bookingTone, driverBookingActions, driverTripActions, hasDeparted, isLateCancel, isoToNzLocal, money, nzDateTime,
  nzLocalToIso, nzOffsetMinutes, passengerActions, PAYMENT_LABELS, seatsLeftText, shareText, TRIP_LABELS, tripProblem, tripSearchQuery,
  tripTone, type TripForm,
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

describe("FarmConnect rides (F.5)", () => {
  it("turns New Zealand times into UTC in summer and winter", () => {
    // Summer (NZDT, UTC+13): 7:30 am on 15 Jan 2027 is 18:30 the day before in UTC.
    expect(nzLocalToIso("2027-01-15", "07:30")).toBe("2027-01-14T18:30:00.000Z");
    // Winter (NZST, UTC+12): 7:30 am on 15 Jul 2027 is 19:30 the day before in UTC.
    expect(nzLocalToIso("2027-07-15", "07:30")).toBe("2027-07-14T19:30:00.000Z");
    // Just after the change back to standard time (first Sunday of April 2027 is 4 Apr).
    expect(nzLocalToIso("2027-04-04", "12:00")).toBe("2027-04-04T00:00:00.000Z");
    // Just after the change to daylight time (last Sunday of September 2027 is 26 Sep).
    expect(nzLocalToIso("2027-09-26", "12:00")).toBe("2027-09-25T23:00:00.000Z");
    // Times close to the change need the second correction: 1 am on 4 Apr 2027 is still daylight time (UTC+13) ...
    expect(nzLocalToIso("2027-04-04", "01:00")).toBe("2027-04-03T12:00:00.000Z");
    // ... and 11 pm on 25 Sep 2027 is still standard time (UTC+12), just before daylight time starts.
    expect(nzLocalToIso("2027-09-25", "23:00")).toBe("2027-09-25T11:00:00.000Z");
    expect(nzLocalToIso("2027-01-15", "")).toBe("");
    expect(nzLocalToIso("15/01/2027", "07:30")).toBe("");
    expect(nzLocalToIso("2027-01-15", "7:30")).toBe("");
  });

  it("reads NZ offsets and turns UTC back into NZ form values", () => {
    expect(nzOffsetMinutes(new Date("2027-01-15T00:00:00Z"))).toBe(780);
    expect(nzOffsetMinutes(new Date("2027-07-15T00:00:00Z"))).toBe(720);
    expect(isoToNzLocal("2027-01-14T18:30:00.000Z")).toEqual({ date: "2027-01-15", time: "07:30" });
    expect(isoToNzLocal("2027-07-14T19:05:00Z")).toEqual({ date: "2027-07-15", time: "07:05" });
    expect(isoToNzLocal(null)).toEqual({ date: "", time: "" });
    for (const [d, t] of [["2027-03-01", "23:45"], ["2027-08-31", "00:15"], ["2026-12-25", "12:00"]]) {
      expect(isoToNzLocal(nzLocalToIso(d, t))).toEqual({ date: d, time: t });
    }
  });

  it("shows times in New Zealand time", () => {
    const text = nzDateTime("2027-01-14T18:30:00Z");
    expect(text).toContain("15");
    expect(text).toContain("Jan");
    expect(text).toContain("2027");
    expect(text).toMatch(/7:30\s?am/);
    expect(nzDateTime("2027-07-15T03:00:00Z")).toMatch(/3:00\s?pm/);
    expect(nzDateTime(null)).toBe("–");
  });

  it("writes seats and money", () => {
    expect(seatsLeftText(0)).toBe("No seats left");
    expect(seatsLeftText(-1)).toBe("No seats left");
    expect(seatsLeftText(1)).toBe("1 seat left");
    expect(seatsLeftText(3)).toBe("3 seats left");
    expect(money("25.00")).toBe("NZ$25");
    expect(money("12.5")).toBe("NZ$12.50");
    expect(shareText(null)).toBe("Free");
    expect(shareText("")).toBe("Free");
    expect(shareText("25.00")).toBe("NZ$25 per seat");
    expect(shareText("25.00", 1)).toBe("NZ$25 per seat");
    expect(shareText("12.50", 2)).toBe("NZ$12.50 per seat (NZ$25 for 2 seats)");
    expect(shareText("10", 3)).toBe("NZ$10 per seat (NZ$30 for 3 seats)");
  });

  it("knows a late cancel and a departed trip", () => {
    const now = new Date("2027-01-10T00:00:00Z");
    expect(isLateCancel("accepted", "2027-01-10T11:59:00Z", now)).toBe(true);
    expect(isLateCancel("accepted", "2027-01-10T12:00:00Z", now)).toBe(false);
    expect(isLateCancel("accepted", "2027-01-11T00:00:00Z", now)).toBe(false);
    expect(isLateCancel("pending", "2027-01-10T01:00:00Z", now)).toBe(false);
    expect(hasDeparted("2027-01-10T00:00:00Z", now)).toBe(true);
    expect(hasDeparted("2027-01-10T00:01:00Z", now)).toBe(false);
  });

  it("shows the right passenger actions", () => {
    expect(passengerActions({ status: "pending", payment_status: "not_paid" })).toEqual(["cancel"]);
    expect(passengerActions({ status: "accepted", payment_status: "not_paid" })).toEqual(["cancel", "payment"]);
    expect(passengerActions({ status: "accepted", payment_status: "not_needed" })).toEqual(["cancel"]);
    expect(passengerActions({ status: "completed", payment_status: "paid" })).toEqual(["payment"]);
    expect(passengerActions({ status: "no_show", payment_status: "not_paid" })).toEqual([]);
    expect(passengerActions({ status: "rejected", payment_status: "not_paid" })).toEqual([]);
    expect(passengerActions({ status: "cancelled", payment_status: "not_paid" })).toEqual([]);
  });

  it("shows the right driver actions", () => {
    const now = new Date("2027-01-10T00:00:00Z");
    const future = { status: "published" as const, departs_at: "2027-01-12T00:00:00Z" };
    const gone = { status: "published" as const, departs_at: "2027-01-09T00:00:00Z" };
    const done = { status: "completed" as const, departs_at: "2027-01-09T00:00:00Z" };
    expect(driverBookingActions({ status: "pending", payment_status: "not_paid" }, future, now)).toEqual(["decide"]);
    expect(driverBookingActions({ status: "pending", payment_status: "not_paid" }, gone, now)).toEqual([]);
    expect(driverBookingActions({ status: "pending", payment_status: "not_paid" }, { ...future, status: "cancelled" }, now)).toEqual([]);
    expect(driverBookingActions({ status: "accepted", payment_status: "not_paid" }, future, now)).toEqual(["cancel", "payment"]);
    expect(driverBookingActions({ status: "accepted", payment_status: "not_needed" }, future, now)).toEqual(["cancel"]);
    expect(driverBookingActions({ status: "completed", payment_status: "paid" }, done, now)).toEqual(["attendance", "payment"]);
    expect(driverBookingActions({ status: "no_show", payment_status: "not_paid" }, done, now)).toEqual(["attendance"]);
    expect(driverBookingActions({ status: "rejected", payment_status: "not_paid" }, done, now)).toEqual([]);
    // Came / did not come only after the driver marks the ride as done.
    expect(driverBookingActions({ status: "completed", payment_status: "paid" }, gone, now)).toEqual(["payment"]);
    expect(driverTripActions(future, now)).toEqual(["edit", "cancel"]);
    expect(driverTripActions(gone, now)).toEqual(["complete"]);
    expect(driverTripActions(done, now)).toEqual([]);
    expect(driverTripActions({ ...future, status: "cancelled" }, now)).toEqual([]);
  });

  it("checks the trip form", () => {
    const now = new Date("2027-01-10T00:00:00Z"); // 1 pm on 10 Jan in NZ
    const ok: TripForm = {
      origin: "1", destination: "2", date: "2027-01-15", time: "07:30", return_date: "", return_time: "", pickup: "Britomart",
      dropoff: "Orchard gate", vehicle: "car1", seats: "3", free: false, share: "25", job: "", notes: "",
    };
    expect(tripProblem(ok, 4, now)).toBe("");
    expect(tripProblem({ ...ok, free: true, share: "" }, 4, now)).toBe("");
    expect(tripProblem({ ...ok, origin: "" }, 4, now)).toContain("where the ride starts");
    expect(tripProblem({ ...ok, destination: "1" }, 4, now)).toContain("different");
    expect(tripProblem({ ...ok, time: "" }, 4, now)).toContain("date and time");
    expect(tripProblem({ ...ok, date: "2027-01-10", time: "12:59" }, 4, now)).toContain("future");
    expect(tripProblem({ ...ok, date: "2027-01-10", time: "13:01" }, 4, now)).toBe("");
    expect(tripProblem({ ...ok, date: "2027-03-12" }, 4, now)).toContain("60 days");
    expect(tripProblem({ ...ok, return_date: "2027-01-15", return_time: "" }, 4, now)).toContain("both");
    expect(tripProblem({ ...ok, return_date: "2027-01-15", return_time: "07:30" }, 4, now)).toContain("after you leave");
    expect(tripProblem({ ...ok, return_date: "2027-01-15", return_time: "18:00" }, 4, now)).toBe("");
    expect(tripProblem({ ...ok, return_date: "2027-01-18", return_time: "08:00" }, 4, now)).toContain("3 days");
    expect(tripProblem({ ...ok, pickup: "  " }, 4, now)).toContain("pick up");
    expect(tripProblem({ ...ok, vehicle: "" }, 4, now)).toContain("car");
    expect(tripProblem({ ...ok, seats: "0" }, 4, now)).toContain("at least 1");
    expect(tripProblem({ ...ok, seats: "1.5" }, 4, now)).toContain("at least 1");
    expect(tripProblem({ ...ok, seats: "4" }, 4, now)).toBe("");
    expect(tripProblem({ ...ok, seats: "5" }, 4, now)).toBe("This car has 4 passenger seats.");
    expect(tripProblem({ ...ok, seats: "2" }, 1, now)).toBe("This car has 1 passenger seat.");
    expect(tripProblem({ ...ok, seats: "9" }, null, now)).toBe("");
    expect(tripProblem({ ...ok, share: "" }, 4, now)).toContain("share");
    expect(tripProblem({ ...ok, share: "0" }, 4, now)).toContain("share");
    expect(tripProblem({ ...ok, share: "200" }, 4, now)).toBe("");
    expect(tripProblem({ ...ok, share: "200.5" }, 4, now)).toContain("200");
  });

  it("builds the ride search query", () => {
    expect(tripSearchQuery({})).toBe("");
    expect(tripSearchQuery({ from: "1", to: "", date: "2027-01-15", page: 1 })).toBe("?from=1&date=2027-01-15");
    expect(tripSearchQuery({ to: "3", page: 2 })).toBe("?to=3&page=2");
  });

  it("labels and colours", () => {
    expect(TRIP_LABELS.published).toBe("Published");
    expect(BOOKING_LABELS.pending).toBe("Waiting for the driver");
    expect(BOOKING_LABELS.no_show).toBe("Did not come");
    expect(PAYMENT_LABELS.not_needed).toBe("Free ride");
    expect(bookingTone("accepted")).toBe("ok");
    expect(bookingTone("completed")).toBe("ok");
    expect(bookingTone("pending")).toBe("needs");
    expect(bookingTone("rejected")).toBe("");
    expect(tripTone("published")).toBe("ok");
    expect(tripTone("cancelled")).toBe("");
  });
});

/* ---------- Dashboards (task F.8a) ---------- */
import { render, screen, fireEvent } from "@testing-library/react";
import { createElement } from "react";
import { MemoryRouter } from "react-router-dom";

import { BarList, ColumnChart, LineChart } from "../components/charts";
import {
  countBars, labelEvery, moneyExact, nextExpiryText, niceMax, niceTicks, percentText, STUDENT_STATUS_LABELS, sumCounts, toNumbers, weekLabel,
} from "../farmconnect";

describe("FarmConnect dashboard helpers", () => {
  it("labels weeks in NZ style without shifting the day", () => {
    expect(weekLabel("2026-09-14")).toBe("14 Sep");
    expect(weekLabel("2026-01-05")).toBe("5 Jan");
    expect(weekLabel("2026-12-28")).toBe("28 Dec");
    expect(weekLabel("not a date")).toBe("not a date");
    expect(weekLabel("2026-13-01")).toBe("2026-13-01");
  });

  it("formats percent and money", () => {
    expect(percentText(null)).toBe("–");
    expect(percentText(undefined)).toBe("–");
    expect(percentText(0)).toBe("0%");
    expect(percentText(66.6)).toBe("67%");
    expect(moneyExact("120")).toBe("NZ$120.00");
    expect(moneyExact(25.5)).toBe("NZ$25.50");
    expect(moneyExact("oops")).toBe("NZ$0.00");
  });

  it("picks round chart tops that are never below the data", () => {
    expect(niceMax(0)).toBe(1);
    expect(niceMax(-3)).toBe(1);
    expect(niceMax(1)).toBe(1);
    expect(niceMax(7)).toBe(8);
    expect(niceMax(13)).toBe(15);
    expect(niceMax(21)).toBe(25);
    expect(niceMax(230)).toBe(250);
    expect(niceMax(1000)).toBe(1000);
    expect(niceMax(1001)).toBe(1500);
    for (const m of [0.3, 3, 9.9, 44, 97, 101, 999]) expect(niceMax(m)).toBeGreaterThanOrEqual(m);
    expect(niceTicks(7)).toEqual([0, 2, 4, 6, 8]);
    expect(niceTicks(25)).toEqual([0, 5, 10, 15, 20, 25]);
    expect(niceTicks(22)).toEqual([0, 5, 10, 15, 20, 25]);
    expect(niceTicks(52)).toEqual([0, 20, 40, 60]);
    expect(niceTicks(0)).toEqual([0, 0.25, 0.5, 0.75, 1]);
    expect(niceTicks(100, { count: 2 })).toEqual([0, 50, 100]);
    // counts never get half steps
    expect(niceTicks(3, { integer: true })).toEqual([0, 1, 2, 3]);
    expect(niceTicks(2, { integer: true })).toEqual([0, 1, 2]);
    expect(niceTicks(0, { integer: true })).toEqual([0, 1]);
    expect(niceTicks(1.5, { integer: true })).toEqual([0, 1, 2]);
    expect(niceTicks(9, { integer: true })).toEqual([0, 2, 4, 6, 8, 10]);
    expect(niceTicks(13, { integer: true })).toEqual([0, 5, 10, 15]);
    for (const m of [1, 2, 3, 4, 5, 6, 7, 9, 11, 13, 17, 23, 31]) {
      const t = niceTicks(m, { integer: true });
      expect(t.every(Number.isInteger)).toBe(true);
      expect(t[t.length - 1]).toBeGreaterThanOrEqual(m);
      expect(t.length).toBeLessThanOrEqual(7);
    }
  });

  it("thins x labels so they never overlap", () => {
    expect(labelEvery(12, 600)).toBe(1);
    expect(labelEvery(26, 300)).toBe(5);
    expect(labelEvery(12, 300)).toBe(2);
    expect(labelEvery(0, 300)).toBe(1);
    expect(labelEvery(4, 10)).toBe(4);
  });

  it("turns counts into bars in a fixed order and adds them up", () => {
    expect(toNumbers(["12.50", 3, "x"])).toEqual([12.5, 3, 0]);
    expect(sumCounts({ approved: 3, rejected: 2 })).toBe(5);
    expect(sumCounts({})).toBe(0);
    const bars = countBars({ approved: 4, pending_email: 1 }, STUDENT_STATUS_LABELS);
    expect(bars[0]).toEqual({ key: "pending_email", label: "Email not checked", value: 1 });
    expect(bars.find((b) => b.key === "approved")?.value).toBe(4);
    expect(bars.find((b) => b.key === "closed")?.value).toBe(0);
    expect(bars).toHaveLength(8);
  });

  it("says when a licence, rego or WoF runs out", () => {
    expect(nextExpiryText({ what: "wof", date: "2026-12-23", days: 20 })).toBe("WoF runs out on 23 Dec 2026 (in 20 days)");
    expect(nextExpiryText({ what: "licence", date: "2026-12-04", days: 1 })).toBe("Licence runs out on 4 Dec 2026 (in 1 day)");
    expect(nextExpiryText({ what: "rego", date: "2026-12-03", days: 0 })).toBe("Registration (rego) runs out today (3 Dec 2026)");
    expect(nextExpiryText({ what: "wof", date: "2026-11-30", days: -3 })).toBe("WoF ran out on 30 Nov 2026 (3 days ago)");
    expect(nextExpiryText({ what: "wof", date: "2026-12-02", days: -1 })).toBe("WoF ran out on 2 Dec 2026 (1 day ago)");
  });
});

describe("Dashboard charts", () => {
  const wrap = (el: ReturnType<typeof createElement>) => render(createElement(MemoryRouter, null, el));

  it("draws columns with a legend, a tooltip on focus and a table", () => {
    const { container } = wrap(createElement(ColumnChart, {
      title: "Joined", desc: "test", labels: ["7 Sep", "14 Sep"],
      series: [{ name: "Joined", values: [2, 5], slot: 1 }, { name: "Verified", values: [1, 0], slot: 2 }],
    }));
    expect(container.querySelector("svg title")?.textContent).toBe("Joined");
    expect(screen.getAllByText("Verified").length).toBeGreaterThan(0); // legend (+ table header)
    expect(container.querySelectorAll("path").length).toBe(3); // the zero bar is not drawn
    const hits = container.querySelectorAll("rect.hit");
    expect(hits).toHaveLength(2);
    fireEvent.focus(hits[1]);
    expect(screen.getByRole("status").textContent).toContain("14 Sep");
    expect(screen.getByRole("status").textContent).toContain("Joined: 5");
    expect(screen.getByText("Show as a table")).toBeTruthy();
    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
  });

  it("stacks columns without drawing empty segments and labels the weeks", () => {
    const { container } = wrap(createElement(ColumnChart, {
      stacked: true, title: "Rides", desc: "test", labels: ["7 Sep", "14 Sep", "21 Sep"],
      series: [{ name: "Completed", values: [2, 0, 1], slot: 1 }, { name: "Cancelled", values: [0, 1, 1], slot: 2 }],
    }));
    expect(container.querySelectorAll("path")).toHaveLength(4);
    const xLabels = [...container.querySelectorAll("svg text")].map((t) => t.textContent);
    expect(xLabels).toEqual(expect.arrayContaining(["7 Sep", "14 Sep", "21 Sep"]));
  });

  it("says when there is nothing to show", () => {
    wrap(createElement(LineChart, { title: "Hours", desc: "d", labels: ["7 Sep"], series: [{ name: "Actual", values: [0], slot: 1 }] }));
    expect(screen.getByText("Nothing in these weeks yet.")).toBeTruthy();
  });

  it("prints every bar's value and hides empty rows when asked", () => {
    wrap(createElement(BarList, { title: "Status", hideZero: true, items: [{ label: "Verified", value: 4 }, { label: "Closed", value: 0 }] }));
    expect(screen.getByText("Verified")).toBeTruthy();
    expect(screen.getByText("4")).toBeTruthy();
    expect(screen.queryByText("Closed")).toBeNull();
  });
});
