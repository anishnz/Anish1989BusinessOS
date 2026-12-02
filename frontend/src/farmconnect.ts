/** Helpers for the FarmConnect pages (task F.1). */
import type { StudentProfile, StudentStatus } from "./types";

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
