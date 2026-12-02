import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { useAuth } from "../auth";
import JobForm from "../components/JobForm";
import { useData } from "../components/useData";
import { dateRangeText, JOB_STATE_LABELS, jobState, listOf, today } from "../farmconnect";
import type { Farm, StaffJob } from "../types";

const STATUSES = [
  { value: "", label: "All" },
  { value: "draft", label: "Drafts" },
  { value: "published", label: "Published" },
  { value: "closed", label: "Closed" },
];

/** Farm jobs for staff: list, filters and add (task F.3). */
export default function FarmJobs() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const status = params.get("status") ?? "";
  const farm = params.get("farm") ?? "";
  const adding = params.get("add") === "1" && can("farmconnect.edit");
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (farm) query.set("farm", farm);
  if (params.get("q")) query.set("q", params.get("q")!);
  const { data, error } = useData<StaffJob[] | { results: StaffJob[] }>(`/api/farmconnect/staff/jobs/?${query}`);
  const farms = useData<Farm[] | { results: Farm[] }>("/api/farmconnect/staff/farms/");
  const jobs = listOf(data);
  const day = today();

  function update(changes: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v); else next.delete(k);
    }
    setParams(next);
  }

  return (
    <div className="grid">
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>Farm jobs</h1>
        <Link to="/farms" className="button">Farms</Link>
        {can("farmconnect.edit") && !adding && <button className="primary" onClick={() => update({ add: "1" })}>Add job</button>}
      </div>
      {adding && (
        <div className="card">
          <div className="row"><h2 style={{ margin: 0, marginRight: "auto" }}>New job</h2><button onClick={() => update({ add: "" })}>Cancel</button></div>
          <JobForm farm={farm} onSaved={(j) => navigate(`/farm-jobs/${j.id}`)} />
        </div>
      )}
      <div className="row" role="tablist" aria-label="Which jobs">
        {STATUSES.map((s) => (
          <button key={s.value} role="tab" aria-selected={status === s.value} className={status === s.value ? "primary" : ""} onClick={() => update({ status: s.value })}>{s.label}</button>
        ))}
      </div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); update({ q }); }}>
        <select id="fj-farm" aria-label="Farm" value={farm} onChange={(e) => update({ farm: e.target.value })}>
          <option value="">All farms</option>
          {listOf(farms.data).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select>
        <input aria-label="Search jobs" placeholder="Title or farm" value={q} onChange={(e) => setQ(e.target.value)} />
        <button type="submit">Search</button>
      </form>
      {error && <p className="error">{error}</p>}
      <div className="card table-wrap">
        <table>
          <thead><tr><th>Job</th><th>Farm</th><th>Dates</th><th>State</th><th className="num">New</th><th className="num">Accepted</th></tr></thead>
          <tbody>
            {jobs.map((j) => {
              const waiting = (j.application_counts.applied ?? 0) + (j.application_counts.under_review ?? 0);
              return (
                <tr key={j.id} className="link" onClick={() => navigate(`/farm-jobs/${j.id}`)}>
                  <td><Link to={`/farm-jobs/${j.id}`} onClick={(e) => e.stopPropagation()}>{j.title}</Link>
                    {j.verified_only && <div className="muted small">Verified students only</div>}</td>
                  <td>{j.farm_name}<div className="muted small">{j.region_name}</div></td>
                  <td>{dateRangeText(j.start_date, j.end_date)}</td>
                  <td><span className={`pill ${jobState(j, day) === "open" ? "ok" : ""}`}>{JOB_STATE_LABELS[jobState(j, day)]}</span></td>
                  <td className="num">{waiting > 0 ? <span className="pill needs">{waiting}</span> : 0}</td>
                  <td className="num">{j.accepted_count} of {j.workers_required}</td>
                </tr>
              );
            })}
            {data && jobs.length === 0 && <tr><td colSpan={6} className="muted">No jobs here.</td></tr>}
            {!data && !error && <tr><td colSpan={6} className="muted">Loading…</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
