import { useState } from "react";
import { Link } from "react-router-dom";

import { api, when } from "../api";
import { useData } from "../components/useData";
import { hoursText, HOURS_NOTICE } from "../farmconnect";
import type { HoursList, HoursRecord } from "../types";
import { CalendarClock, PageHero } from "../components/illustrations";

/** A student's scheduled and actual work hours, entered by staff (task F.2). Read only, with a "This looks wrong" flag. */
export default function StudentHours() {
  const { data, error, reload } = useData<HoursList>("/api/farmconnect/me/hours/");
  const [flagging, setFlagging] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  async function flag(record: HoursRecord) {
    if (note.trim().length < 3) return setProblem("Tell us what is wrong (at least 3 characters).");
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      await api(`/api/farmconnect/me/hours/${record.id}/flag/`, { method: "POST", body: { note: note.trim() } });
      await reload();
      setFlagging(null);
      setNote("");
      setSaved("Thank you. The team will check this entry.");
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid" style={{ maxWidth: 820 }}>
      <p className="small"><Link to="/student">← My account</Link></p>
      <PageHero title="My hours" art={<CalendarClock />}>
        <p>The hours staff planned and recorded for you.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{HOURS_NOTICE}</p>
      <p className="muted small" style={{ margin: 0 }}>The FarmConnect team enters these hours. If an entry looks wrong, tell us.</p>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Each week</h2>
        {data.weeks.length === 0 ? <p className="muted">No hours yet.</p> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Week starting</th><th className="num">Scheduled</th><th className="num">Actual</th></tr></thead>
            <tbody>
              {data.weeks.map((w) => (
                <tr key={w.week_start}><td>{w.week_start}</td><td className="num">{hoursText(w.scheduled)}</td><td className="num">{hoursText(w.actual)}</td></tr>
              ))}
            </tbody>
          </table></div>
        )}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Each day</h2>
        {data.records.length === 0 ? <p className="muted">No hours yet.</p> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Date</th><th className="num">Scheduled</th><th className="num">Actual</th><th>Note</th><th></th></tr></thead>
            <tbody>
              {data.records.map((r) => (
                <tr key={r.id} className={r.flagged ? "flagged" : ""}>
                  <td>{r.date}</td>
                  <td className="num">{hoursText(r.scheduled_hours)}</td>
                  <td className="num">{hoursText(r.actual_hours)}</td>
                  <td>{r.job_title && <div className="small">{r.job_title}</div>}{r.note}{r.flagged && <div className="small"><strong>You said:</strong> {r.flag_note} <span className="muted">({when(r.flagged_at)})</span></div>}</td>
                  <td>
                    {flagging === r.id ? (
                      <div className="grid" style={{ gap: 6, minWidth: 200 }}>
                        <label htmlFor={`f-${r.id}`} className="small">What is wrong?</label>
                        <input id={`f-${r.id}`} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
                        <div className="row" style={{ gap: 6 }}>
                          <button className="primary small" disabled={busy} onClick={() => flag(r)}>Send</button>
                          <button className="small" onClick={() => { setFlagging(null); setNote(""); }}>Cancel</button>
                        </div>
                      </div>
                    ) : !r.flagged && (
                      <button className="small" disabled={busy} onClick={() => { setFlagging(r.id); setNote(""); setProblem(""); }}>This looks wrong</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </div>
    </div>
  );
}
