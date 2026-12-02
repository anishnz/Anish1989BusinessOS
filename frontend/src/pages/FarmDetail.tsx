import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { useAuth } from "../auth";
import FarmForm from "../components/FarmForm";
import { useData } from "../components/useData";
import { dateRangeText, JOB_STATE_LABELS, jobState, listOf, today } from "../farmconnect";
import type { Farm, StaffJob } from "../types";

/** One farm: details (change with FarmConnect – Edit) and its jobs (task F.3). */
export default function FarmDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const { data: farm, error, setData } = useData<Farm>(`/api/farmconnect/staff/farms/${id}/`);
  const jobs = useData<StaffJob[] | { results: StaffJob[] }>(`/api/farmconnect/staff/jobs/?farm=${id}`);
  const [saved, setSaved] = useState("");

  if (error) return <div className="grid"><p className="small"><Link to="/farms">← Farms</Link></p><p className="error">{error}</p></div>;
  if (!farm) return <p className="muted">Loading…</p>;
  const day = today();
  return (
    <div className="grid" style={{ maxWidth: 1000 }}>
      <p className="small"><Link to="/farms">← Farms</Link></p>
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>{farm.name}</h1>
        <span className={`pill ${farm.status === "published" ? "ok" : ""}`}>{farm.status === "published" ? "Published" : farm.status === "draft" ? "Draft" : "Archived"}</span>
      </div>
      {saved && <p className="muted" role="status">{saved}</p>}
      <div className="card">
        <FarmForm key={farm.updated_at} farm={farm} readOnly={!can("farmconnect.edit")} onSaved={(f) => { setData(f); setSaved("Saved."); }} />
      </div>
      <div className="card">
        <div className="row">
          <h2 style={{ margin: 0, marginRight: "auto" }}>Jobs at this farm</h2>
          {can("farmconnect.edit") && <Link to={`/farm-jobs?add=1&farm=${farm.id}`} className="button">Add a job</Link>}
        </div>
        <div className="table-wrap"><table>
          <thead><tr><th>Job</th><th>Dates</th><th>State</th><th className="num">Accepted</th></tr></thead>
          <tbody>
            {listOf(jobs.data).map((j) => (
              <tr key={j.id}>
                <td><Link to={`/farm-jobs/${j.id}`}>{j.title}</Link></td>
                <td>{dateRangeText(j.start_date, j.end_date)}</td>
                <td>{JOB_STATE_LABELS[jobState(j, day)]}</td>
                <td className="num">{j.accepted_count} of {j.workers_required}</td>
              </tr>
            ))}
            {jobs.data && listOf(jobs.data).length === 0 && <tr><td colSpan={4} className="muted">No jobs yet.</td></tr>}
          </tbody>
        </table></div>
      </div>
    </div>
  );
}
