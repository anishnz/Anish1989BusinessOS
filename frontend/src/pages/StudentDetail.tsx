import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, when } from "../api";
import { useAuth } from "../auth";
import StudentWorkCards from "../components/StudentWorkCards";
import { useData } from "../components/useData";
import { fileSize, listOf, tone } from "../farmconnect";
import type { StaffDriverRow, StudentDocument, StudentProfile } from "../types";

/** "Driver: Approved driver → open" when this student has a driver profile (task F.4). */
function DriverLine({ studentId }: { studentId: string }) {
  const { data } = useData<StaffDriverRow[] | { results: StaffDriverRow[] }>(`/api/farmconnect/staff/drivers/?student=${studentId}`);
  const driver = listOf(data).find((d) => d.student.id === studentId);
  if (!driver) return null;
  return (
    <p className="card" style={{ margin: 0 }}>
      <strong>Driver:</strong> <span className={`pill ${driver.status === "approved" ? "ok" : ""}`}>{driver.status_label}</span>{" "}
      <Link to={`/drivers/${driver.id}`}>Open the driver page</Link>
    </p>
  );
}

/** One FarmConnect student for staff (task F.1): details, documents and decisions. */
export default function StudentDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const { data, setData, error } = useData<StudentProfile>(`/api/farmconnect/students/${id}/`);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [expiry, setExpiry] = useState("");
  const [reason, setReason] = useState("");
  const [accountReason, setAccountReason] = useState("");

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  async function run(path: string, body: unknown) {
    setBusy(true);
    setProblem("");
    try {
      setData(await api<StudentProfile>(path, { method: "POST", body }));
      setReason("");
      setExpiry("");
      setAccountReason("");
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  // The student ID queue only; a driver licence photo is checked on the driver page (task F.4).
  const waiting: StudentDocument | undefined = data.documents.find((d) => d.status === "under_review" && d.kind !== "driver_licence");
  const row = (label: string, value: string | null | undefined) => (
    <tr><td className="muted">{label}</td><td>{value || "–"}</td></tr>
  );

  return (
    <div className="grid" style={{ maxWidth: 980 }}>
      <p className="small"><Link to="/students">← Students</Link></p>
      <div className="row">
        <h1 style={{ marginRight: "auto" }}>{data.public_username ?? "Email not checked"} · {data.first_name} {data.last_name}</h1>
        <span className={`pill ${tone(data.status)}`}>{data.status_label}</span>
      </div>
      {data.status_reason && <p className="notice" style={{ margin: 0 }}>Reason: {data.status_reason}</p>}
      {problem && <p className="error" role="alert">{problem}</p>}

      {waiting && can("farmconnect.approve") && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Check the student ID</h2>
          <p>
            <a href={`/api/farmconnect/documents/${waiting.id}/file/`} target="_blank" rel="noopener">Open {waiting.original_name}</a>
            <span className="muted small"> · {fileSize(waiting.size)} · uploaded {when(waiting.uploaded_at)} · every look is recorded</span>
          </p>
          <p className="small muted">Check that the card is a current New Zealand student ID, the name matches the account, and the photo is clear.</p>
          <div className="row">
            <label htmlFor="d-expiry" style={{ margin: 0 }}>Expires on</label>
            <input id="d-expiry" type="date" value={expiry} onChange={(e) => setExpiry(e.target.value)} />
            <button className="primary" disabled={busy || !expiry} onClick={() => run(`/api/farmconnect/documents/${waiting.id}/decision/`, { approve: true, expires_on: expiry })}>Approve</button>
          </div>
          <div className="row" style={{ marginTop: 10 }}>
            <input aria-label="Why is it rejected?" placeholder="Why is it rejected? (the student sees this)" maxLength={300} value={reason}
              onChange={(e) => setReason(e.target.value)} style={{ flex: 1, minWidth: 220 }} />
            <button disabled={busy || !reason.trim()} onClick={() => run(`/api/farmconnect/documents/${waiting.id}/decision/`, { approve: false, reason })}>Reject</button>
          </div>
        </div>
      )}

      <div className="two">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Details</h2>
          <table><tbody>
            {row("Student code", data.student_code)}
            {row("Email", data.email)}
            {row("NZ mobile", data.nz_mobile)}
            {row("WhatsApp", data.whatsapp)}
            {row("Telegram", data.telegram)}
            {row("College", data.college_name)}
            {row("Course", data.course)}
            {row("Study ends", data.study_ends)}
            {row("Said they are a Nepali student", data.declared_nepali_student ? "Yes" : "No")}
            {row("Signed up", when(data.created_at))}
            {row("Verified", data.verified_at ? `${when(data.verified_at)} by ${data.verified_by_email}` : "")}
          </tbody></table>
        </div>
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Documents</h2>
          {data.documents.length === 0 ? <p className="muted">None yet.</p> : (
            <table><tbody>
              {data.documents.map((d) => (
                <tr key={d.id}>
                  <td>{d.has_file && can("farmconnect.approve") ? <a href={`/api/farmconnect/documents/${d.id}/file/`} target="_blank" rel="noopener">{d.kind_label}</a> : d.kind_label}
                    <div className="muted small">{when(d.uploaded_at)}</div></td>
                  <td>{d.status_label}{d.reason && <div className="small">{d.reason}</div>}
                    {d.reviewed_by_email && <div className="muted small">{d.reviewed_by_email}</div>}</td>
                  <td>{d.expires_on ? `Expires ${d.expires_on}` : ""}</td>
                </tr>
              ))}
            </tbody></table>
          )}
        </div>
      </div>

      {id && <DriverLine studentId={id} />}

      {data.status !== "closed" && id && <StudentWorkCards studentId={id} />}

      {can("farmconnect.edit") && data.status !== "closed" && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Account</h2>
          {data.status === "suspended" || data.status === "rejected" ? (
            <button disabled={busy} onClick={() => run(`/api/farmconnect/students/${id}/account/`, { action: "reinstate" })}>Reinstate</button>
          ) : (
            <div className="row">
              <input aria-label="Reason" placeholder="Reason (the student sees this)" maxLength={300} value={accountReason}
                onChange={(e) => setAccountReason(e.target.value)} style={{ flex: 1, minWidth: 220 }} />
              <button disabled={busy || !accountReason.trim()} onClick={() => run(`/api/farmconnect/students/${id}/account/`, { action: "suspend", reason: accountReason })}>Suspend</button>
              <button disabled={busy || !accountReason.trim()} onClick={() => run(`/api/farmconnect/students/${id}/account/`, { action: "reject", reason: accountReason })}>Not eligible</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
