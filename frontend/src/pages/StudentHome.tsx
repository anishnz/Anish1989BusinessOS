import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError, when } from "../api";
import { useAuth } from "../auth";
import { useData } from "../components/useData";
import { canUpload, fileProblem, fileSize, nextStep, tone } from "../farmconnect";
import type { College, StudentProfile } from "../types";
import { PageHero, Students } from "../components/illustrations";

const EDITABLE = ["first_name", "middle_name", "last_name", "nz_mobile", "whatsapp", "telegram", "college", "course", "study_ends"] as const;
type Editable = (typeof EDITABLE)[number];

/** A student's own FarmConnect account (task F.1): status, documents and details. */
export default function StudentHome() {
  const { data, setData, error } = useData<StudentProfile>("/api/farmconnect/me/");
  const colleges = useData<College[]>("/api/farmconnect/colleges/");
  const { logout } = useAuth();
  const [form, setForm] = useState<Record<Editable, string> | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);
  const [closing, setClosing] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const values = form ?? (Object.fromEntries(EDITABLE.map((k) => [k, data[k] === null ? "" : String(data[k])])) as Record<Editable, string>);

  async function run(work: () => Promise<StudentProfile>, done = "") {
    setBusy(true);
    setProblem("");
    setErrors({});
    setSaved("");
    try {
      setData(await work());
      setSaved(done);
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.data && typeof e.data === "object" && "fields" in e.data) setErrors((e.data as { fields: Record<string, string> }).fields);
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function uploadFile() {
    const file = fileInput.current?.files?.[0];
    if (!file) return;
    const issue = fileProblem(file);
    if (issue) {
      setProblem(issue);
      return;
    }
    const body = new FormData();
    body.append("file", file);
    if (await run(() => api<StudentProfile>("/api/farmconnect/me/documents/", { method: "POST", body }), "Uploaded. We will email you when it is checked.")) {
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const body = Object.fromEntries(EDITABLE.filter((k) => values[k] !== (data![k] === null ? "" : String(data![k]))).map((k) => [k, values[k] || null]));
    if (Object.keys(body).length === 0) return setSaved("Nothing to save.");
    if (await run(() => api<StudentProfile>("/api/farmconnect/me/", { method: "PATCH", body }), "Saved.")) setForm(null);
  }

  async function closeAccount() {
    setBusy(true);
    try {
      await api("/api/farmconnect/me/close/", { method: "POST", body: { confirm: closing } });
      await logout();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      setBusy(false);
    }
  }

  const set = (key: Editable) => (e: { target: { value: string } }) => setForm({ ...values, [key]: e.target.value });
  const input = (key: Editable, label: string, props: Record<string, unknown> = {}) => (
    <div>
      <label htmlFor={`s-${key}`}>{label}</label>
      <input id={`s-${key}`} value={values[key]} onChange={set(key)} style={{ width: "100%" }} {...props} />
      {errors[key] && <p className="error small" style={{ margin: "4px 0 0" }}>{errors[key]}</p>}
    </div>
  );

  return (
    <div className="grid" style={{ maxWidth: 820 }}>
      <PageHero title="My FarmConnect account" art={<Students />}>
        <p>Hello{data.first_name ? `, ${data.first_name}` : ""}. Find farm work and rides with other students.</p>
        <p><span className={`pill ${tone(data.status)}`}>{data.status === "approved" ? "✓ Verified" : data.status_label}</span></p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{nextStep(data)}</p>
      {data.status === "pending_email" && (
        <p><button disabled={busy} onClick={() => run(async () => { await api("/api/farmconnect/me/resend-verification/", { method: "POST" }); return data; }, "We sent the email again.")}>Send the email again</button></p>
      )}
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Public name</h2>
        <p style={{ margin: 0 }}>{data.public_username ? <>Username <strong>{data.public_username}</strong> · student code <strong>{data.student_code}</strong></> : "Your username is made when you check your email."}</p>
        <p className="muted small">Only the username and the verified badge are shown to others.</p>
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Work</h2>
        <p style={{ margin: 0 }} className="row">
          <Link to="/student/dashboard" className="button">My dashboard</Link>
          <Link to="/student/availability" className="button">My availability</Link>
          <Link to="/student/hours" className="button">My hours</Link>
          <Link to="/jobs" className="button">Farm jobs</Link>
          <Link to="/student/applications" className="button">My applications</Link>
          <Link to="/student/driving" className="button">Driving</Link>
          <Link to="/rides" className="button">Rides</Link>
          <Link to="/student/bookings" className="button">My rides</Link>
        </p>
        {data.status !== "approved" && <p className="muted small">You can set your availability after your account is verified.</p>}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Student ID</h2>
        {data.documents.length === 0 ? <p className="muted">No documents yet.</p> : (
          <div className="table-wrap"><table>
            <thead><tr><th>File</th><th>Uploaded</th><th>Status</th><th>Expires</th><th></th></tr></thead>
            <tbody>
              {data.documents.map((d) => (
                <tr key={d.id}>
                  <td>{d.has_file ? <a href={`/api/farmconnect/me/documents/${d.id}/file/`} target="_blank" rel="noopener">{d.original_name}</a> : <span className="muted">deleted</span>}
                    <div className="muted small">{fileSize(d.size)}</div></td>
                  <td>{when(d.uploaded_at)}</td>
                  <td>{d.status_label}{d.reason && <div className="small">{d.reason}</div>}</td>
                  <td>{d.expires_on ?? "–"}</td>
                  <td>{d.status === "under_review" && <button disabled={busy} onClick={() => run(() => api<StudentProfile>(`/api/farmconnect/me/documents/${d.id}/`, { method: "DELETE" }), "Deleted.")}>Delete</button>}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
        {canUpload(data) && (
          <div className="row" style={{ marginTop: 12 }}>
            <label htmlFor="s-file" style={{ margin: 0 }}>Upload your student ID (PDF, JPG or PNG, up to 5 MB)</label>
            <input id="s-file" ref={fileInput} type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" />
            <button className="primary" disabled={busy} onClick={uploadFile}>Upload</button>
          </div>
        )}
        <p className="muted small">Your documents are encrypted and only the verification team can open them. They are deleted when you close your account.</p>
      </div>

      <form className="card" onSubmit={save}>
        <h2 style={{ marginTop: 0 }}>My details</h2>
        <p className="muted small" style={{ marginTop: 0 }}>Email: {data.email}</p>
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0 14px" }}>
          {input("first_name", "First name", { maxLength: 60 })}
          {input("middle_name", "Middle name", { maxLength: 60 })}
          {input("last_name", "Last name", { maxLength: 60 })}
          {input("nz_mobile", "NZ mobile", { type: "tel" })}
          {input("whatsapp", "WhatsApp", { type: "tel" })}
          {input("telegram", "Telegram username", { maxLength: 40 })}
          <div>
            <label htmlFor="s-college">College</label>
            <select id="s-college" value={values.college} onChange={set("college")} style={{ width: "100%" }}>
              <option value="">Not given</option>
              {colleges.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          {input("course", "Course", { maxLength: 150 })}
          {input("study_ends", "Study ends", { type: "date" })}
        </div>
        <p><button className="primary" type="submit" disabled={busy || !form}>Save</button></p>
      </form>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Close my account</h2>
        <p className="muted small">This deletes your documents and your details, and logs you out. It cannot be undone.</p>
        <div className="row">
          <label htmlFor="s-close" style={{ margin: 0 }}>Type CLOSE to confirm</label>
          <input id="s-close" value={closing} onChange={(e) => setClosing(e.target.value)} style={{ width: 120 }} />
          <button disabled={busy || closing !== "CLOSE"} onClick={closeAccount}>Close my account</button>
        </div>
      </div>
    </div>
  );
}
