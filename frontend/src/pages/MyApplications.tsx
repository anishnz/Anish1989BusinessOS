import { useState } from "react";
import { Link } from "react-router-dom";

import { api, when } from "../api";
import { useData } from "../components/useData";
import { applicationTone, canWithdraw, dateRangeText, JOBS_NOTICE } from "../farmconnect";
import type { Application } from "../types";
import { EmptyState, OrchardHills, PageHero } from "../components/illustrations";

/** A student's job applications, with withdraw (task F.3). */
export default function MyApplications() {
  const { data, error, reload } = useData<Application[]>("/api/farmconnect/me/applications/");
  const [confirming, setConfirming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");

  async function withdraw(a: Application) {
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      await api(`/api/farmconnect/me/applications/${a.id}/withdraw/`, { method: "POST" });
      setConfirming(null);
      setSaved(`You withdrew your application for ${a.job_title}.`);
      await reload();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid" style={{ maxWidth: 900 }}>
      <p className="small"><Link to="/student">← My account</Link></p>
      <PageHero title="My applications" art={<OrchardHills />}>
        <p>Farm jobs you applied for, and where each one is.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{JOBS_NOTICE}</p>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && data.length === 0 && <EmptyState><p>You have not applied for a job yet. <Link to="/jobs">See farm jobs</Link></p></EmptyState>}
      {data && data.length > 0 && (
        <div className="card table-wrap">
          <table>
            <thead><tr><th>Job</th><th>Dates</th><th>Applied</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {data.map((a) => (
                <tr key={a.id}>
                  <td><Link to={`/jobs/${a.job}`}>{a.job_title}</Link><div className="muted small">{a.farm_name}</div></td>
                  <td>{dateRangeText(a.start_date, a.end_date)}</td>
                  <td>{when(a.applied_at)}</td>
                  <td>
                    <span className={`pill ${applicationTone(a.status)}`}>{a.status_label}</span>
                    {a.reason && <div className="small" style={{ marginTop: 4 }}>{a.reason}</div>}
                  </td>
                  <td>
                    {(a.can_withdraw ?? canWithdraw(a.status)) && (confirming === a.id ? (
                      <div className="grid" style={{ gap: 6, minWidth: 180 }}>
                        <span className="small">Withdraw this application?</span>
                        <div className="row" style={{ gap: 6 }}>
                          <button className="small" disabled={busy} onClick={() => withdraw(a)}>Yes, withdraw</button>
                          <button className="small" onClick={() => setConfirming(null)}>No</button>
                        </div>
                      </div>
                    ) : (
                      <button className="small" disabled={busy} onClick={() => setConfirming(a.id)} aria-label={`Withdraw application for ${a.job_title}`}>Withdraw</button>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
