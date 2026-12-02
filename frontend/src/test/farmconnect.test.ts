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
