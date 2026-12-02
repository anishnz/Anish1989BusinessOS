import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api";
import { useData } from "../components/useData";
import { byWeekday, exceptionProblem, fieldErrors, hhmm, hoursText, HOURS_NOTICE, REASONS, slotProblem, today, WEEKDAYS } from "../farmconnect";
import type { AvailabilityException, AvailabilityPreferences, AvailabilitySlot, MyAvailability, Region, StudentProfile } from "../types";
import { CalendarClock, PageHero } from "../components/illustrations";

const EMPTY_SLOT = { weekday: "0", start_time: "", end_time: "", effective_from: "", effective_until: "" };
const EMPTY_EXCEPTION = { start_date: "", end_date: "", kind: "unavailable" as AvailabilityException["kind"], start_time: "", end_time: "", reason: "exam" as AvailabilityException["reason"], note: "" };

/** A student's weekly availability, date exceptions and work preferences (task F.2). */
export default function StudentAvailability() {
  const me = useData<StudentProfile>("/api/farmconnect/me/");
  const avail = useData<MyAvailability>("/api/farmconnect/me/availability/");
  const prefs = useData<AvailabilityPreferences>("/api/farmconnect/me/preferences/");
  const regions = useData<Region[]>("/api/farmconnect/regions/");
  const [slot, setSlot] = useState(EMPTY_SLOT);
  const [editing, setEditing] = useState<string | null>(null);
  const [exc, setExc] = useState(EMPTY_EXCEPTION);
  const [prefForm, setPrefForm] = useState<{ preferred_region: string; desired_weekly_hours: string; available_from: string } | null>(null);
  const [problem, setProblem] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);

  const error = me.error || avail.error || prefs.error;
  if (error) return <p className="error">{error}</p>;
  if (!me.data || !avail.data || !prefs.data) return <p className="muted">Loading…</p>;
  const canEdit = me.data.status === "approved";
  const data = avail.data;
  const p = prefs.data;
  const prefValues = prefForm ?? {
    preferred_region: p.preferred_region === null ? "" : String(p.preferred_region),
    desired_weekly_hours: p.desired_weekly_hours ?? "",
    available_from: p.available_from ?? "",
  };

  async function run(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    setProblem("");
    setErrors({});
    setSaved("");
    try {
      await work();
      await avail.reload();
      setSaved(done);
      return true;
    } catch (e) {
      setErrors(e instanceof ApiError ? fieldErrors(e.data) : {});
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function saveSlot(e: FormEvent) {
    e.preventDefault();
    const body = {
      weekday: Number(slot.weekday),
      start_time: slot.start_time,
      end_time: slot.end_time,
      effective_from: slot.effective_from || null,
      effective_until: slot.effective_until || null,
    };
    const issue = slotProblem({ ...body, id: editing ?? undefined }, data.slots);
    if (issue) return setProblem(issue);
    const path = editing ? `/api/farmconnect/me/availability/${editing}/` : "/api/farmconnect/me/availability/";
    if (await run(() => api(path, { method: editing ? "PATCH" : "POST", body }), editing ? "Time changed." : "Time added.")) {
      setSlot(EMPTY_SLOT);
      setEditing(null);
    }
  }

  function edit(s: AvailabilitySlot) {
    setEditing(s.id);
    setSlot({ weekday: String(s.weekday), start_time: hhmm(s.start_time), end_time: hhmm(s.end_time), effective_from: s.effective_from ?? "", effective_until: s.effective_until ?? "" });
  }

  async function saveException(e: FormEvent) {
    e.preventDefault();
    const body = { ...exc, start_time: exc.start_time || null, end_time: exc.end_time || null };
    const issue = exceptionProblem(body);
    if (issue) return setProblem(issue);
    if (await run(() => api("/api/farmconnect/me/availability-exceptions/", { method: "POST", body }), "Date added.")) setExc(EMPTY_EXCEPTION);
  }

  async function savePrefs(e: FormEvent) {
    e.preventDefault();
    const body = {
      preferred_region: prefValues.preferred_region ? Number(prefValues.preferred_region) : null,
      desired_weekly_hours: prefValues.desired_weekly_hours || null,
      available_from: prefValues.available_from || null,
    };
    setBusy(true);
    setProblem("");
    setErrors({});
    setSaved("");
    try {
      prefs.setData(await api<AvailabilityPreferences>("/api/farmconnect/me/preferences/", { method: "PATCH", body }));
      setPrefForm(null);
      setSaved("Preferences saved.");
    } catch (err) {
      setErrors(err instanceof ApiError ? fieldErrors(err.data) : {});
      setProblem(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const err = (key: string) => errors[key] && <p className="error small" style={{ margin: "4px 0 0" }}>{errors[key]}</p>;
  const now = today();

  return (
    <div className="grid" style={{ maxWidth: 820 }}>
      <p className="small"><Link to="/student">← My account</Link></p>
      <PageHero title="My availability" art={<CalendarClock />}>
        <p>Tell the team when you can work each week.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{HOURS_NOTICE}</p>
      {!canEdit && <p className="muted" style={{ margin: 0 }}>Your account must be verified before you can change your availability.</p>}
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      <div className="card">
        <div className="row">
          <h2 style={{ margin: 0, marginRight: "auto" }}>Every week</h2>
          <span className="pill">{hoursText(data.weekly_hours)} hours a week</span>
        </div>
        <div className="table-wrap"><table>
          <tbody>
            {byWeekday(data.slots).map(({ day, slots }) => (
              <tr key={day}>
                <td style={{ width: 120 }}><strong>{day}</strong></td>
                <td>
                  {slots.length === 0 ? <span className="muted">Not free</span> : slots.map((s) => (
                    <div key={s.id} className="row" style={{ gap: 6, marginBottom: 4 }}>
                      <span>{hhmm(s.start_time)}–{hhmm(s.end_time)} <span className="muted small">({hoursText(s.hours)} h)</span></span>
                      {(s.effective_from || s.effective_until) && (
                        <span className="muted small">{s.effective_from ? `from ${s.effective_from}` : ""} {s.effective_until ? `until ${s.effective_until}` : ""}</span>
                      )}
                      {canEdit && <>
                        <button className="small" disabled={busy} onClick={() => edit(s)} aria-label={`Change ${day} ${hhmm(s.start_time)}`}>Change</button>
                        <button className="small" disabled={busy} onClick={() => run(() => api(`/api/farmconnect/me/availability/${s.id}/`, { method: "DELETE" }), "Time deleted.")} aria-label={`Delete ${day} ${hhmm(s.start_time)}`}>Delete</button>
                      </>}
                    </div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>

        {canEdit && (
          <form onSubmit={saveSlot} style={{ marginTop: 12 }}>
            <h3 style={{ margin: "0 0 8px" }}>{editing ? "Change a time" : "Add a time"}</h3>
            <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: "0 12px" }}>
              <div>
                <label htmlFor="a-day">Day</label>
                <select id="a-day" value={slot.weekday} onChange={(e) => setSlot({ ...slot, weekday: e.target.value })} style={{ width: "100%" }}>
                  {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
                </select>
                {err("weekday")}
              </div>
              <div>
                <label htmlFor="a-start">Start time</label>
                <input id="a-start" type="time" required value={slot.start_time} onChange={(e) => setSlot({ ...slot, start_time: e.target.value })} style={{ width: "100%" }} />
                {err("start_time")}
              </div>
              <div>
                <label htmlFor="a-end">End time</label>
                <input id="a-end" type="time" required value={slot.end_time} onChange={(e) => setSlot({ ...slot, end_time: e.target.value })} style={{ width: "100%" }} />
                {err("end_time")}
              </div>
              <div>
                <label htmlFor="a-from">First date (optional)</label>
                <input id="a-from" type="date" value={slot.effective_from} onChange={(e) => setSlot({ ...slot, effective_from: e.target.value })} style={{ width: "100%" }} />
                {err("effective_from")}
              </div>
              <div>
                <label htmlFor="a-until">Last date (optional)</label>
                <input id="a-until" type="date" value={slot.effective_until} onChange={(e) => setSlot({ ...slot, effective_until: e.target.value })} style={{ width: "100%" }} />
                {err("effective_until")}
              </div>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="primary" type="submit" disabled={busy}>{editing ? "Save change" : "Add time"}</button>
              {editing && <button type="button" onClick={() => { setEditing(null); setSlot(EMPTY_SLOT); }}>Cancel</button>}
            </div>
          </form>
        )}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Date changes</h2>
        <p className="muted small" style={{ marginTop: 0 }}>Add exams, holidays or timetable changes. Leave the times empty if you are away the whole day.</p>
        {data.exceptions.length === 0 ? <p className="muted">None.</p> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Dates</th><th>Type</th><th>Times</th><th>Reason</th><th></th></tr></thead>
            <tbody>
              {data.exceptions.map((x) => (
                <tr key={x.id}>
                  <td>{x.start_date === x.end_date ? x.start_date : `${x.start_date} to ${x.end_date}`}</td>
                  <td>{x.kind === "unavailable" ? "Not free" : "Extra free time"}</td>
                  <td>{x.start_time ? `${hhmm(x.start_time)}–${hhmm(x.end_time)}` : "All day"}</td>
                  <td>{x.reason_label}{x.note && <div className="muted small">{x.note}</div>}</td>
                  <td>{canEdit && x.end_date >= now && (
                    <button className="small" disabled={busy} onClick={() => run(() => api(`/api/farmconnect/me/availability-exceptions/${x.id}/`, { method: "DELETE" }), "Date deleted.")}>Delete</button>
                  )}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
        {canEdit && (
          <form onSubmit={saveException} style={{ marginTop: 12 }}>
            <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: "0 12px" }}>
              <div>
                <label htmlFor="x-start">First date</label>
                <input id="x-start" type="date" required value={exc.start_date} onChange={(e) => setExc({ ...exc, start_date: e.target.value, end_date: exc.end_date || e.target.value })} style={{ width: "100%" }} />
                {err("start_date")}
              </div>
              <div>
                <label htmlFor="x-end">Last date</label>
                <input id="x-end" type="date" required value={exc.end_date} onChange={(e) => setExc({ ...exc, end_date: e.target.value })} style={{ width: "100%" }} />
                {err("end_date")}
              </div>
              <div>
                <label htmlFor="x-kind">Type</label>
                <select id="x-kind" value={exc.kind} onChange={(e) => setExc({ ...exc, kind: e.target.value as AvailabilityException["kind"] })} style={{ width: "100%" }}>
                  <option value="unavailable">Not free</option>
                  <option value="available">Extra free time</option>
                </select>
              </div>
              <div>
                <label htmlFor="x-from">Start time{exc.kind === "unavailable" ? " (optional)" : ""}</label>
                <input id="x-from" type="time" value={exc.start_time} onChange={(e) => setExc({ ...exc, start_time: e.target.value })} style={{ width: "100%" }} />
                {err("start_time")}
              </div>
              <div>
                <label htmlFor="x-to">End time{exc.kind === "unavailable" ? " (optional)" : ""}</label>
                <input id="x-to" type="time" value={exc.end_time} onChange={(e) => setExc({ ...exc, end_time: e.target.value })} style={{ width: "100%" }} />
                {err("end_time")}
              </div>
              <div>
                <label htmlFor="x-reason">Reason</label>
                <select id="x-reason" value={exc.reason} onChange={(e) => setExc({ ...exc, reason: e.target.value as AvailabilityException["reason"] })} style={{ width: "100%" }}>
                  {REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
                </select>
              </div>
            </div>
            <label htmlFor="x-note">Note (optional)</label>
            <input id="x-note" maxLength={200} value={exc.note} onChange={(e) => setExc({ ...exc, note: e.target.value })} style={{ width: "100%" }} />
            {err("note")}
            <p><button className="primary" type="submit" disabled={busy}>Add date</button></p>
          </form>
        )}
      </div>

      <form className="card" onSubmit={savePrefs}>
        <h2 style={{ marginTop: 0 }}>Work preferences</h2>
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0 12px" }}>
          <div>
            <label htmlFor="p-region">Preferred region</label>
            <select id="p-region" disabled={!canEdit} value={prefValues.preferred_region} onChange={(e) => setPrefForm({ ...prefValues, preferred_region: e.target.value })} style={{ width: "100%" }}>
              <option value="">No preference</option>
              {regions.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
            {err("preferred_region")}
          </div>
          <div>
            <label htmlFor="p-hours">Hours I would like each week</label>
            <input id="p-hours" type="number" min="0.25" max="80" step="0.25" disabled={!canEdit} value={prefValues.desired_weekly_hours}
              onChange={(e) => setPrefForm({ ...prefValues, desired_weekly_hours: e.target.value })} style={{ width: "100%" }} />
            {err("desired_weekly_hours")}
          </div>
          <div>
            <label htmlFor="p-from">Free to start from</label>
            <input id="p-from" type="date" disabled={!canEdit} value={prefValues.available_from}
              onChange={(e) => setPrefForm({ ...prefValues, available_from: e.target.value })} style={{ width: "100%" }} />
            {err("available_from")}
          </div>
        </div>
        <p className="muted small">This is what you would like. It is not a promise of work.</p>
        {canEdit && <p><button className="primary" type="submit" disabled={busy || !prefForm}>Save preferences</button></p>}
      </form>
    </div>
  );
}
