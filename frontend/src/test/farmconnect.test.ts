import { describe, expect, it } from "vitest";

import { canUpload, fileProblem, fileSize, MAX_FILE_BYTES, nextStep, tone } from "../farmconnect";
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
