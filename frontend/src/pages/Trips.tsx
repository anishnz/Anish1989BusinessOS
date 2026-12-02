import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useData } from "../components/useData";
import { listOf, nzDateTime, seatsLeftText, shareText, TRIP_LABELS, tripTone } from "../farmconnect";
import type { Region, StaffTrip, TripStatus } from "../types";

/** All carpool trips for staff (task F.5). */
export default function Trips() {
  const [params, setParams] = useSearchParams();
  const filters = { status: params.get("status") ?? "", from: params.get("from") ?? "", to: params.get("to") ?? "", date: params.get("date") ?? "" };
  const [form, setForm] = useState(filters);
  const regions = useData<Region[]>("/api/farmconnect/regions/?all=1");
  const q = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString();
  const { data, error } = useData<StaffTrip[] | { results: StaffTrip[] }>(`/api/farmconnect/staff/trips/${q ? `?${q}` : ""}`);
  const rows = listOf(data);

  function search(e: FormEvent) {
    e.preventDefault();
    setParams(new URLSearchParams(Object.entries(form).filter(([, v]) => v)));
  }

  return (
    <div className="grid" style={{ maxWidth: 1100 }}>
      <h1 style={{ margin: 0 }}>Trips</h1>
      <form className="card" onSubmit={search} aria-label="Filter trips">
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: "0 10px" }}>
          <div>
            <label htmlFor="s-status">Status</label>
            <select id="s-status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })} style={{ width: "100%" }}>
              <option value="">Any</option>
              {(Object.keys(TRIP_LABELS) as TripStatus[]).map((s) => <option key={s} value={s}>{TRIP_LABELS[s]}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="s-from">From</label>
            <select id="s-from" value={form.from} onChange={(e) => setForm({ ...form, from: e.target.value })} style={{ width: "100%" }}>
              <option value="">Anywhere</option>
              {regions.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="s-to">To</label>
            <select id="s-to" value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })} style={{ width: "100%" }}>
              <option value="">Anywhere</option>
              {regions.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="s-date">Date</label>
            <input id="s-date" type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} style={{ width: "100%" }} />
          </div>
        </div>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="primary" type="submit">Show</button>
          <button type="button" onClick={() => { setForm({ status: "", from: "", to: "", date: "" }); setParams(new URLSearchParams()); }}>Clear</button>
        </div>
      </form>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && rows.length === 0 && <p className="muted">No trips match.</p>}
      {rows.length > 0 && (
        <div className="card table-wrap">
          <table>
            <thead><tr><th>Trip</th><th>Leaves (NZ time)</th><th>Driver</th><th>Seats</th><th>Cost</th><th>Status</th></tr></thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id}>
                  <td><Link to={`/trips/${t.id}`}>{t.origin_name} → {t.destination_name}</Link></td>
                  <td>{nzDateTime(t.departs_at)}</td>
                  <td>{t.driver.first_name}{t.driver.public_username ? <div className="muted small">{t.driver.public_username}</div> : null}</td>
                  <td>{t.seats_offered} · {seatsLeftText(t.seats_left)}</td>
                  <td>{t.free ? "Free" : shareText(t.share_per_seat)}</td>
                  <td><span className={`pill ${tripTone(t.status)}`}>{TRIP_LABELS[t.status]}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
