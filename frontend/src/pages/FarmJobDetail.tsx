import { Fragment, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, when } from "../api";
import { useAuth } from "../auth";
import JobForm from "../components/JobForm";
import { useData } from "../components/useData";
import { APPLICATION_LABELS, applicationTone, JOB_STATE_LABELS, jobState, listOf, MOVE_LABELS, staffMoves, today } from "../farmconnect";
import type { ApplicationStatus, StaffApplication, StaffJob } from "../types";

/** One farm job for staff: edit, publish, close, and manage its applications (task F.3). */
export default function FarmJobDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const editable = can("farmconnect.edit");
  const { data: job, error, setData, reload } = useData<StaffJob>(`/api/farmconnect/staff/jobs/${id}/`);
  const apps = useData<StaffApplication[] | { results: StaffApplication[] }>(`/api/farmconnect/staff/applications/?job=${id}`);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [message, setMessage] = useState("");
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [history, setHistory] = useState<Record<string, StaffApplication>>({});

  async function run(work: () => Promise<string | void>, done: string) {
    setBusy(true);
    setProblem("");
    setMessage("");
    try {
      const extra = await work();
      setMessage(extra ? `${done} ${extra}` : done);
      return true;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function move(a: StaffApplication, status: ApplicationStatus) {
    if (status === "rejected" && reason.trim().length < 3) return setProblem("Write the reason the student will see (at least 3 characters).");
    await run(async () => {
      const saved = await api<StaffApplication>(`/api/farmconnect/staff/applications/${a.id}/status/`, {
        method: "POST", body: status === "rejected" ? { status, reason: reason.trim() } : { status },
      });
      setRejecting(null);
      setReason("");
      if (history[a.id]) setHistory({ ...history, [a.id]: await api<StaffApplication>(`/api/farmconnect/staff/applications/${a.id}/`) });
      await Promise.all([apps.reload(), reload()]);
      return saved.warning;
    }, `${a.student.public_username ?? "Student"}: ${APPLICATION_LABELS[status]}.`);
  }

  async function toggleHistory(a: StaffApplication) {
    if (history[a.id]) {
      const next = { ...history };
      delete next[a.id];
      return setHistory(next);
    }
    try {
      setHistory({ ...history, [a.id]: await api<StaffApplication>(`/api/farmconnect/staff/applications/${a.id}/`) });
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    }
  }

  if (error) return <div className="grid"><p className="small"><Link to="/farm-jobs">← Farm jobs</Link></p><p className="error">{error}</p></div>;
  if (!job) return <p className="muted">Loading…</p>;
  const state = jobState(job, today());
  const list = listOf(apps.data);

  return (
    <div className="grid" style={{ maxWidth: 1100 }}>
      <p className="small"><Link to="/farm-jobs">← Farm jobs</Link> · <Link to={`/farms/${job.farm}`}>{job.farm_name}</Link></p>
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>{job.title}</h1>
        <span className={`pill ${state === "open" ? "ok" : ""}`}>{JOB_STATE_LABELS[state]}</span>
        <span className="muted small">Version {job.version}</span>
      </div>
      {problem && <p className="error" role="alert">{problem}</p>}
      {message && <p className="muted" role="status">{message}</p>}
      {editable && (
        <div className="row">
          {job.status !== "published" && (
            <button className="primary" disabled={busy} onClick={() => run(async () => { setData(await api<StaffJob>(`/api/farmconnect/staff/jobs/${job.id}/publish/`, { method: "POST" })); }, "Published. Students can now find this job.")}>
              {job.status === "closed" ? "Publish again" : "Publish"}
            </button>
          )}
          {job.status === "published" && (
            <button disabled={busy} onClick={() => run(async () => { setData(await api<StaffJob>(`/api/farmconnect/staff/jobs/${job.id}/close/`, { method: "POST" })); }, "Closed. Students no longer see this job.")}>
              Close job
            </button>
          )}
        </div>
      )}

      <div className="card">
        <div className="row">
          <h2 style={{ margin: 0, marginRight: "auto" }}>Applications</h2>
          <span className="muted small">{job.accepted_count} of {job.workers_required} accepted</span>
        </div>
        {apps.error && <p className="error">{apps.error}</p>}
        {apps.data && list.length === 0 && <p className="muted">No applications yet.</p>}
        {list.length > 0 && (
          <div className="table-wrap"><table>
            <thead><tr><th>Student</th><th>Applied</th><th>Note</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {list.map((a) => (
                <Fragment key={a.id}>
                  <tr>
                    <td>
                      <Link to={`/students/${a.student.id}`}>{a.student.public_username ?? "(no username)"}</Link>
                      <div className="muted small">{a.student.student_code ?? ""} · {a.student.name}</div>
                      {a.student_was_verified
                        ? <span className="pill ok" style={{ marginTop: 4 }}>Verified</span>
                        : <span className="pill needs" style={{ marginTop: 4 }} title={`Now: ${a.student.status_label}`}>Not verified when applying</span>}
                    </td>
                    <td>{when(a.applied_at)}<div className="muted small">Job version {a.job_version}</div></td>
                    <td className="small" style={{ maxWidth: 280, whiteSpace: "pre-wrap" }}>{a.cover_note || <span className="muted">–</span>}</td>
                    <td><span className={`pill ${applicationTone(a.status)}`}>{a.status_label}</span>
                      {a.reason && <div className="small" style={{ marginTop: 4 }}>{a.reason}</div>}</td>
                    <td>
                      <div className="row" style={{ gap: 4 }}>
                        {editable && staffMoves(a.status).filter((s) => s !== "rejected").map((s) => (
                          <button key={s} className="small" disabled={busy} onClick={() => move(a, s)}>{MOVE_LABELS[s]}</button>
                        ))}
                        {editable && staffMoves(a.status).includes("rejected") && rejecting !== a.id && (
                          <button className="small" disabled={busy} onClick={() => { setRejecting(a.id); setReason(""); }}>Reject</button>
                        )}
                        <button className="small" onClick={() => toggleHistory(a)} aria-expanded={!!history[a.id]}>History</button>
                      </div>
                      {rejecting === a.id && (
                        <div className="grid" style={{ gap: 6, marginTop: 6, minWidth: 220 }}>
                          <label htmlFor={`r-${a.id}`} className="small">Reason (the student sees this)</label>
                          <input id={`r-${a.id}`} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
                          <div className="row" style={{ gap: 6 }}>
                            <button className="small" disabled={busy} onClick={() => move(a, "rejected")}>Reject</button>
                            <button className="small" onClick={() => setRejecting(null)}>Cancel</button>
                          </div>
                        </div>
                      )}
                    </td>
                  </tr>
                  {history[a.id] && (
                    <tr>
                      <td colSpan={5}>
                        <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                          {(history[a.id].events ?? []).map((ev, i) => (
                            <li key={i}>
                              {when(ev.at)}: {ev.from_status ? `${APPLICATION_LABELS[ev.from_status as ApplicationStatus] ?? ev.from_status} → ` : ""}
                              {APPLICATION_LABELS[ev.to_status as ApplicationStatus] ?? ev.to_status}
                              {ev.actor_name ? ` by ${ev.actor_name}` : ""}{ev.note ? ` (${ev.note})` : ""}
                            </li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table></div>
        )}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Job details</h2>
        <JobForm key={`${job.id}-${job.version}-${job.updated_at ?? ""}`} job={job} readOnly={!editable}
          onSaved={(j) => { setData(j); setMessage("Saved."); }} />
      </div>
    </div>
  );
}
