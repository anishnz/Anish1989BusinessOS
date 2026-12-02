import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { api } from "../api";
import { useData } from "../components/useData";
import { applyState, dateRangeText, dateText, JOBS_NOTICE, PAY_NOTE } from "../farmconnect";
import type { JobDetail as Job, StudentProfile } from "../types";

function Line({ label, value }: { label: string; value: string | number | null | undefined }) {
  if (value === null || value === undefined || value === "") return null;
  return <tr><td className="muted" style={{ width: "34%" }}>{label}</td><td style={{ whiteSpace: "pre-wrap" }}>{value}</td></tr>;
}

/** One farm job for a student, with the apply form (task F.3). */
export default function JobDetail() {
  const { id } = useParams();
  const { data: job, error, reload } = useData<Job>(`/api/farmconnect/jobs/${id}/`);
  const me = useData<StudentProfile>("/api/farmconnect/me/");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");

  if (error) return <div className="grid"><p className="small"><Link to="/jobs">← Farm jobs</Link></p><p className="error">{error}</p></div>;
  if (!job) return <p className="muted">Loading…</p>;

  const state = applyState(job, me.data?.status);

  async function apply(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await api(`/api/farmconnect/jobs/${id}/apply/`, { method: "POST", body: { cover_note: note.trim() } });
      setNote("");
      setDone("Your application is sent. We emailed you a copy. You can follow it under My applications.");
      await reload();
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const f = job.farm;
  return (
    <div className="grid" style={{ maxWidth: 820 }}>
      <p className="small"><Link to="/jobs">← Farm jobs</Link></p>
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>{job.title}</h1>
        {job.verified_only && <span className="pill">Verified students only</span>}
      </div>
      <p className="notice" style={{ margin: 0 }}>{JOBS_NOTICE}</p>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>The job</h2>
        <table><tbody>
          <Line label="Farm" value={`${job.farm_name} · ${job.region_name}`} />
          <Line label="Where" value={job.location} />
          <Line label="Type of work" value={job.work_type_label} />
          <Line label="Dates" value={dateRangeText(job.start_date, job.end_date)} />
          <Line label="Days" value={job.working_days} />
          <Line label="Hours" value={job.working_hours} />
          <Line label="Workers needed" value={job.workers_required} />
          {job.pay_text && <tr><td className="muted">Pay</td><td>{job.pay_text}<div className="muted small">{PAY_NOTE}</div></td></tr>}
          <Line label="Apply by" value={job.application_deadline ? dateText(job.application_deadline) : ""} />
          <Line label="What you need" value={job.requirements} />
          <Line label="Transport" value={job.transport_text} />
          <Line label="Where to stay" value={job.accommodation_text} />
        </tbody></table>
        {job.description && <p style={{ whiteSpace: "pre-wrap" }}>{job.description}</p>}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>About the farm</h2>
        <table><tbody>
          <Line label="Farm" value={f.name} />
          <Line label="Kind" value={f.category_label} />
          <Line label="Region" value={f.region_name} />
          {f.website && /^https:\/\//.test(f.website) && (
            <tr><td className="muted">Website</td><td><a href={f.website} target="_blank" rel="noopener noreferrer">{f.website}</a></td></tr>
          )}
          <Line label="Transport" value={f.transport_notes} />
          <Line label="Where to stay" value={f.accommodation_notes} />
        </tbody></table>
        {f.about && <p style={{ whiteSpace: "pre-wrap" }}>{f.about}</p>}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Apply</h2>
        {done && <p role="status">{done}</p>}
        {problem && <p className="error" role="alert">{problem}</p>}
        {state.show === "applied" && (
          <p>{state.message} <Link to="/student/applications">My applications</Link></p>
        )}
        {state.show === "blocked" && <p className="muted">{state.message}</p>}
        {state.show === "form" && (
          <form onSubmit={apply}>
            <label htmlFor="a-note">A short note to the team (optional)</label>
            <textarea id="a-note" rows={4} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} style={{ width: "100%" }}
              placeholder="For example: when you can start, or farm work you have done before." />
            <p className="muted small" style={{ margin: "4px 0 8px" }}>{note.length} of 1000 characters</p>
            <button className="primary" type="submit" disabled={busy}>Apply for this job</button>
          </form>
        )}
      </div>
    </div>
  );
}
