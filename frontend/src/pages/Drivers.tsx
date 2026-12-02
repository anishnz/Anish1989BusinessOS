import { useState } from "react";
import { Link } from "react-router-dom";

import { when } from "../api";
import { useData } from "../components/useData";
import { DRIVER_LABELS, driverTone, expiryLevel, expiryText, listOf, today } from "../farmconnect";
import type { DriverStatus, StaffDriverRow } from "../types";

const STATUSES = Object.keys(DRIVER_LABELS) as DriverStatus[];

/** Staff: drivers and cars waiting to be checked, or drivers by status (task F.4). */
export default function Drivers() {
  const [status, setStatus] = useState("");
  const { data, error } = useData<StaffDriverRow[] | { results: StaffDriverRow[] }>(
    `/api/farmconnect/staff/drivers/${status ? `?status=${status}` : ""}`,
  );
  const rows = listOf(data);
  const day = today();

  return (
    <div className="grid">
      <h1 style={{ margin: 0 }}>Drivers</h1>
      <div className="row">
        <label>
          Show{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Waiting to be checked</option>
            {STATUSES.map((s) => <option key={s} value={s}>{DRIVER_LABELS[s]}</option>)}
          </select>
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && rows.length === 0 && <p className="muted">{status ? "No drivers with this status." : "Nothing is waiting to be checked."}</p>}
      {rows.length > 0 && (
        <div className="card table-wrap">
          <table>
            <thead><tr><th>Driver</th><th>Status</th><th>Licence</th><th>Cars to check</th><th>Updated</th></tr></thead>
            <tbody>
              {rows.map((d) => {
                const level = expiryLevel(d.licence_expires, day);
                return (
                  <tr key={d.id}>
                    <td>
                      <Link to={`/drivers/${d.id}`}>{d.student.public_username || "(no username)"}</Link>
                      <div className="muted small">{d.student.student_code} · {d.student.name}</div>
                    </td>
                    <td><span className={`pill ${driverTone(d.status)}`}>{d.status_label}</span></td>
                    <td>
                      {d.licence_number_hint ? `…${d.licence_number_hint}` : "–"}
                      <div className={`small ${level === "expired" ? "error" : level === "soon" ? "warning-text" : "muted"}`}>
                        {d.licence_expires ? expiryText(d.licence_expires, day) : "Not checked yet"}
                      </div>
                    </td>
                    <td>{d.vehicles_to_check || "–"}</td>
                    <td>{when(d.updated_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
