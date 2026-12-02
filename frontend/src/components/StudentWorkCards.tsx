import { useState, type FormEvent } from "react";

import { api, ApiError, when } from "../api";
import { useAuth } from "../auth";
import { byWeekday, fieldErrors, flaggedCount, hhmm, hoursProblem, hoursText, listOf } from "../farmconnect";
import type { HoursList, HoursRecord, StaffAvailability, StaffJob } from "../types";
import { useData } from "./useData";

const EMPTY = { date: "", scheduled_hours: "", actual_hours: "", note: "", job: "" };

/** Staff view of one student's availability (read only) and work hours (add, change, delete) — task F.2. */
export default function StudentWorkCards({ studentId }: { studentId: string }) {
  const { can } = useAuth();
  const avail = useData<StaffAvailability>(`/api/farmconnect/students/${studentId}/availability/`);
  const hours = useData<HoursList>(`/api/farmconnect/students/${studentId}/hours/`);
  const jobs = useData<StaffJob[] | { results: StaffJob[] }>(can("farmconnect.edit") ? "/api/farmconnect/staff/jobs/" : null);
  const [form, setForm] = useState(EMPTY);
  const [editing, setEditing] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const editable = can("farmconnect.edit");

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    setErrors({});
    try {
      await work();
      await hours.reload();
      return true;
    } catch (e) {
      setErrors(e instanceof ApiError ? fieldErrors(e.data) : {});
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const issue = hoursProblem(form);
    if (issue) return setProblem(issue);
    const body = { date: form.date, scheduled_hours: form.scheduled_hours || null, actual_hours: form.actual_hours || null, note: form.note, job: form.job || null };
    const path = editing ? `/api/farmconnect/hours/${editing}/` : `/api/farmconnect/students/${studentId}/hours/`;
    if (await run(() => api(path, { method: editing ? "PATCH" : "POST", body }))) {
      setForm(EMPTY);
      setEditing(null);
    }
  }

  function edit(r: HoursRecord) {
    setEditing(r.id);
    setForm({ date: r.date, scheduled_hours: r.scheduled_hours ?? "", actual_hours: r.actual_hours ?? "", note: r.note, job: r.job ?? "" });
  }

  const err = (key: string) => errors[key] && <p className="error small" style={{ margin: "4px 0 0" }}>{errors[key]}</p>;
  const a = avail.data;
  const h = hours.data;

  return (
    <div className="two">
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Availability</h2>
        {avail.error ? <p className="error">{avail.error}</p> : !a ? <p className="muted">Loading…</p> : (
          <>
            <p className="small" style={{ marginTop: 0 }}>
              Would like <strong>{hoursText(a.preferences.desired_weekly_hours)}</strong> hours a week
              · region <strong>{a.preferences.preferred_region_name || "–"}</strong>
              · free from <strong>{a.preferences.available_from || "–"}</strong>
            </p>
            <p className="small muted">Free now: {hoursText(a.weekly_hours)} hours a week</p>
            <table><tbody>
              {byWeekday(a.slots).map(({ day, slots }) => (
                <tr key={day}>
                  <td className="muted">{day}</td>
                  <td>{slots.length === 0 ? "–" : slots.map((s) => `${hhmm(s.start_time)}–${hhmm(s.end_time)}`).join(", ")}</td>
                </tr>
              ))}
            </tbody></table>
            {a.exceptions.length > 0 && (
              <>
                <h3 style={{ marginBottom: 4 }}>Date changes</h3>
                <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
                  {a.exceptions.map((x) => (
                    <li key={x.id}>
                      {x.start_date === x.end_date ? x.start_date : `${x.start_date} to ${x.end_date}`}: {x.kind === "unavailable" ? "not free" : "extra free time"}
                      {x.start_time ? ` ${hhmm(x.start_time)}–${hhmm(x.end_time)}` : ""} ({x.reason_label})
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
      </div>

      <div className="card">
        <div className="row">
          <h2 style={{ margin: 0, marginRight: "auto" }}>Hours</h2>
          {h && flaggedCount(h.records) > 0 && <span className="pill needs">{flaggedCount(h.records)} flagged</span>}
        </div>
        <p className="muted small">Scheduled and actual hours are kept apart. They are not a visa ruling.</p>
        {problem && <p className="error" role="alert">{problem}</p>}
        {hours.error ? <p className="error">{hours.error}</p> : !h ? <p className="muted">Loading…</p> : h.records.length === 0 ? <p className="muted">No hours yet.</p> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Date</th><th className="num">Sched.</th><th className="num">Actual</th><th></th></tr></thead>
            <tbody>
              {h.records.map((r) => (
                <tr key={r.id} className={r.flagged ? "flagged" : ""}>
                  <td>{r.date}
                    {r.job_title && <div className="small">{r.job_title}</div>}
                    {r.note && <div className="muted small">{r.note}</div>}
                    {r.flagged && <div className="small"><strong>Student says:</strong> {r.flag_note}</div>}
                    <div className="muted small">{r.created_by_name} · {when(r.updated_at)}</div>
                  </td>
                  <td className="num">{hoursText(r.scheduled_hours)}</td>
                  <td className="num">{hoursText(r.actual_hours)}</td>
                  <td>{editable && (
                    <div className="row" style={{ gap: 4 }}>
                      <button className="small" disabled={busy} onClick={() => edit(r)} aria-label={`Change hours on ${r.date}`}>Change</button>
                      <button className="small" disabled={busy} onClick={() => run(() => api(`/api/farmconnect/hours/${r.id}/`, { method: "DELETE" }))} aria-label={`Delete hours on ${r.date}`}>Delete</button>
                    </div>
                  )}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
        {editable && (
          <form onSubmit={save} style={{ marginTop: 12 }}>
            <h3 style={{ margin: "0 0 8px" }}>{editing ? "Change hours (clears the flag)" : "Add hours"}</h3>
            <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(110px, 1fr))", gap: "0 10px" }}>
              <div>
                <label htmlFor="h-date">Date</label>
                <input id="h-date" type="date" required value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} style={{ width: "100%" }} />
                {err("date")}
              </div>
              <div>
                <label htmlFor="h-sched">Scheduled</label>
                <input id="h-sched" type="number" min="0" max="24" step="0.25" value={form.scheduled_hours} onChange={(e) => setForm({ ...form, scheduled_hours: e.target.value })} style={{ width: "100%" }} />
                {err("scheduled_hours")}
              </div>
              <div>
                <label htmlFor="h-actual">Actual</label>
                <input id="h-actual" type="number" min="0" max="24" step="0.25" value={form.actual_hours} onChange={(e) => setForm({ ...form, actual_hours: e.target.value })} style={{ width: "100%" }} />
                {err("actual_hours")}
              </div>
            </div>
            <label htmlFor="h-job">Farm job (optional)</label>
            <select id="h-job" value={form.job} onChange={(e) => setForm({ ...form, job: e.target.value })} style={{ width: "100%" }}>
              <option value="">No job</option>
              {listOf(jobs.data).filter((j) => j.status !== "draft" || j.id === form.job).map((j) => <option key={j.id} value={j.id}>{j.title} · {j.farm_name}</option>)}
            </select>
            {err("job")}
            <label htmlFor="h-note">Note (optional)</label>
            <input id="h-note" maxLength={300} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} style={{ width: "100%" }} />
            {err("note")}
            <div className="row" style={{ marginTop: 10 }}>
              <button className="primary" type="submit" disabled={busy}>{editing ? "Save change" : "Add hours"}</button>
              {editing && <button type="button" onClick={() => { setEditing(null); setForm(EMPTY); }}>Cancel</button>}
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
