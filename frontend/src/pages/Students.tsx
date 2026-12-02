import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { when } from "../api";
import { useData } from "../components/useData";
import { tone } from "../farmconnect";
import type { StudentPage } from "../types";

const TABS = [
  { value: "under_review", label: "To check" },
  { value: "pending_documents", label: "Waiting for ID" },
  { value: "approved", label: "Verified" },
  { value: "expired", label: "Expired" },
  { value: "suspended", label: "Suspended" },
  { value: "rejected", label: "Not eligible" },
  { value: "pending_email", label: "Email not checked" },
  { value: "", label: "All" },
];

/** FarmConnect students and the verification queue (task F.1). */
export default function Students() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const navigate = useNavigate();
  const status = params.get("status") ?? "under_review";
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (params.get("q")) query.set("q", params.get("q")!);
  if (params.get("page")) query.set("page", params.get("page")!);
  const { data, error } = useData<StudentPage>(`/api/farmconnect/students/?${query}`);
  const page = Number(params.get("page") ?? 1);

  function update(changes: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) next.set(k, v);
    if (!next.get("q")) next.delete("q");
    next.delete("page");
    setParams(next);
  }

  const total = data ? Object.values(data.counts).reduce((a, b) => a + b, 0) : 0;
  return (
    <div className="grid">
      <h1>Students</h1>
      <div className="row" role="tablist" aria-label="Which students">
        {TABS.map((t) => (
          <button key={t.value} role="tab" aria-selected={status === t.value} className={status === t.value ? "primary" : ""} onClick={() => update({ status: t.value })}>
            {t.label} · {t.value ? data?.counts[t.value] ?? 0 : total}
          </button>
        ))}
      </div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); update({ q }); }}>
        <input aria-label="Search" placeholder="Username, FC code, name or email" value={q} onChange={(e) => setQ(e.target.value)} />
        <button type="submit">Search</button>
      </form>
      {error && <p className="error">{error}</p>}
      <div className="card table-wrap">
        <table>
          <thead><tr><th>Student</th><th>Name</th><th>College</th><th>Signed up</th><th>Status</th></tr></thead>
          <tbody>
            {data?.results.map((s) => (
              <tr key={s.id} className="link" onClick={() => navigate(`/students/${s.id}`)}>
                <td><Link to={`/students/${s.id}`} onClick={(e) => e.stopPropagation()}>{s.public_username ?? "(email not checked)"}</Link>
                  <div className="muted small">{s.student_code ?? ""}</div></td>
                <td>{s.name}</td>
                <td>{s.college_name || <span className="muted">–</span>}</td>
                <td>{when(s.created_at)}</td>
                <td><span className={`pill ${tone(s.status)}`}>{s.status_label}</span>{s.waiting > 0 && <span className="muted small"> · {s.waiting} to check</span>}</td>
              </tr>
            ))}
            {data && data.results.length === 0 && <tr><td colSpan={5} className="muted">Nobody here.</td></tr>}
            {!data && !error && <tr><td colSpan={5} className="muted">Loading…</td></tr>}
          </tbody>
        </table>
      </div>
      {data && (data.next || data.previous) && (
        <div className="row">
          <button disabled={!data.previous} onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page - 1)); setParams(n); }}>Previous</button>
          <span className="muted">Page {page} · {data.count} students</span>
          <button disabled={!data.next} onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page + 1)); setParams(n); }}>Next</button>
        </div>
      )}
    </div>
  );
}
