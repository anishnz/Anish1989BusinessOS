import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, when } from "../api";
import { useAuth } from "../auth";
import { useData } from "../components/useData";
import {
  DRIVER_NOTICE, driverTone, expiryLevel, expiryText, FULL_LICENCE_TEXT, staffDriverActions, staffVehicleActions, today,
  vehicleName, vehicleTone,
} from "../farmconnect";
import type { DriverNumbers, StaffDriver } from "../types";

function Expiry({ date, label }: { date: string | null; label: string }) {
  const day = today();
  const level = expiryLevel(date, day);
  return <span className={level === "expired" ? "error" : level === "soon" ? "warning-text" : ""}>{label}: {expiryText(date, day)}</span>;
}

/** Staff: one driver, their licence photo and cars, with the decisions (task F.4). */
export default function DriverDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const { data, error, reload } = useData<StaffDriver>(id ? `/api/farmconnect/staff/drivers/${id}/` : null);
  const [numbers, setNumbers] = useState<DriverNumbers | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");
  const [reason, setReason] = useState("");
  const [expiry, setExpiry] = useState("");
  const [docReason, setDocReason] = useState("");
  const [carReasons, setCarReasons] = useState<Record<string, string>>({});

  const approver = can("farmconnect.approve");
  const editor = can("farmconnect.edit") || approver;

  async function run(path: string, body: unknown, message: string) {
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      await api(path, { method: "POST", body });
      setSaved(message);
      setReason("");
      setDocReason("");
      setNumbers(null);
      await reload();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  async function showNumbers() {
    setBusy(true);
    setProblem("");
    try {
      setNumbers(await api<DriverNumbers>(`/api/farmconnect/staff/drivers/${id}/numbers/`));
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  const actions = staffDriverActions(data.status);
  const doc = data.licence_document;
  const plateOf = (vehicleId: string) => numbers?.vehicles.find((v) => v.id === vehicleId)?.registration;

  return (
    <div className="grid" style={{ maxWidth: 1000 }}>
      <p className="small"><Link to="/drivers">← Drivers</Link> · <Link to={`/students/${data.student.id}`}>Student page</Link></p>
      <div className="row" style={{ alignItems: "center" }}>
        <h1 style={{ margin: 0, marginRight: "auto" }}>{data.student.public_username} · {data.student.name}</h1>
        <span className={`pill ${driverTone(data.status)}`}>{data.status_label}</span>
      </div>
      <p className="notice" style={{ margin: 0 }}>{DRIVER_NOTICE}</p>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      <div className="two">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Licence</h2>
          <table><tbody>
            <tr><th scope="row">Student code</th><td>{data.student.student_code}</td></tr>
            <tr><th scope="row">Full licence</th><td>{data.full_licence_confirmed ? `Yes: "${FULL_LICENCE_TEXT}"` : "Not confirmed"}</td></tr>
            <tr><th scope="row">Licence number</th><td>{numbers ? <strong>{numbers.licence_number}</strong> : data.licence_number_hint ? `…${data.licence_number_hint}` : "–"}</td></tr>
            <tr><th scope="row">Expiry</th><td><Expiry date={data.licence_expires} label="Licence" /></td></tr>
            {data.reason && <tr><th scope="row">Reason</th><td>{data.reason}</td></tr>}
            {data.reviewed_at && <tr><th scope="row">Checked</th><td>{when(data.reviewed_at)} by {data.reviewer_name}</td></tr>}
          </tbody></table>
          {approver && !numbers && (
            <div className="grid" style={{ gap: 4, marginTop: 10 }}>
              <div><button disabled={busy} onClick={showNumbers}>Show licence number and plates</button></div>
              <span className="small muted">Every look at these numbers is recorded in the audit log.</span>
            </div>
          )}
        </div>

        <div className="card">
          <h2 style={{ marginTop: 0 }}>Can offer rides?</h2>
          {data.can_publish_trips ? <p className="muted">Yes.</p> : (
            <ul style={{ marginTop: 0 }}>{data.why_not.map((w) => <li key={w}>{w}</li>)}</ul>
          )}
        </div>
      </div>

      <div className="card grid">
        <h2 style={{ margin: 0 }}>Licence photo</h2>
        {!doc && <p className="muted" style={{ margin: 0 }}>No photo yet.</p>}
        {doc && (
          <>
            <p style={{ margin: 0 }}>
              Sent {when(doc.uploaded_at)} · status: <strong>{doc.status.replace("_", " ")}</strong>
              {doc.expires_on && <> · expires {doc.expires_on}</>}
              {doc.reason && <> · {doc.reason}</>}
            </p>
            {approver && <p style={{ margin: 0 }}><a href={`/api/farmconnect/documents/${doc.id}/file/`} target="_blank" rel="noopener">Open the licence photo</a> <span className="small muted">(recorded in the audit log)</span></p>}
            {approver && doc.status === "under_review" && (
              <div className="grid" style={{ gap: 8 }}>
                <p className="small muted" style={{ margin: 0 }}>Check it is a full New Zealand car licence (class 1), the name matches and the number matches. Approving the photo also approves the driver.</p>
                <div className="row">
                  <label>Licence expires <input type="date" value={expiry} onChange={(e) => setExpiry(e.target.value)} /></label>
                  <button className="primary" disabled={busy || !expiry}
                    onClick={() => run(`/api/farmconnect/documents/${doc.id}/decision/`, { approve: true, expires_on: expiry }, "Licence approved.")}>Approve</button>
                </div>
                <div className="row">
                  <input aria-label="Reason for not accepting the licence photo" placeholder="Reason (the driver sees this)" maxLength={300}
                    value={docReason} onChange={(e) => setDocReason(e.target.value)} style={{ flex: 1, minWidth: 220 }} />
                  <button disabled={busy || !docReason.trim()}
                    onClick={() => run(`/api/farmconnect/documents/${doc.id}/decision/`, { approve: false, reason: docReason }, "Licence photo not accepted.")}>Reject</button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      <div className="card table-wrap">
        <h2 style={{ marginTop: 0 }}>Cars</h2>
        {data.vehicles.length === 0 ? <p className="muted">No cars yet.</p> : (
          <table>
            <thead><tr><th>Car</th><th>Plate</th><th>Seats</th><th>Dates</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {data.vehicles.map((v) => (
                <tr key={v.id}>
                  <td>{vehicleName(v)}<div className="small muted">Insured: {v.insured ? "yes" : "no"}</div></td>
                  <td>{plateOf(v.id) ? <strong>{plateOf(v.id)}</strong> : v.registration_hint ? `…${v.registration_hint}` : "–"}</td>
                  <td>{v.passenger_seats}</td>
                  <td className="small"><Expiry date={v.rego_expires} label="Rego" /><br /><Expiry date={v.wof_expires} label="WoF" /></td>
                  <td><span className={`pill ${vehicleTone(v.status)}`}>{v.status_label}</span>{v.reason && <div className="small">{v.reason}</div>}</td>
                  <td>
                    {approver && staffVehicleActions(v.status).length > 0 && (
                      <div className="grid" style={{ gap: 6, minWidth: 200 }}>
                        <button className="small primary" disabled={busy}
                          onClick={() => run(`/api/farmconnect/staff/vehicles/${v.id}/decision/`, { approve: true }, "Car approved.")}>Approve car</button>
                        <input aria-label={`Reason for not accepting ${vehicleName(v)}`} placeholder="Reason (the driver sees this)" maxLength={300}
                          value={carReasons[v.id] ?? ""} onChange={(e) => setCarReasons({ ...carReasons, [v.id]: e.target.value })} />
                        <button className="small" disabled={busy || !(carReasons[v.id] ?? "").trim()}
                          onClick={() => run(`/api/farmconnect/staff/vehicles/${v.id}/decision/`, { approve: false, reason: carReasons[v.id] }, "Car not accepted.")}>Reject car</button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {editor && actions.length > 0 && (
        <div className="card grid">
          <h2 style={{ margin: 0 }}>Driver decision</h2>
          {actions.includes("approve") && approver && (
            <div className="row">
              <button className="primary" disabled={busy}
                onClick={() => run(`/api/farmconnect/staff/drivers/${id}/decision/`, { approve: true }, "Driver approved.")}>Approve driver</button>
              <span className="small muted">Needs an approved licence photo with a future expiry date.</span>
            </div>
          )}
          {(actions.includes("reject") || actions.includes("suspend")) && (
            <div className="row">
              <input aria-label="Reason" placeholder="Reason (the driver sees this)" maxLength={300} value={reason}
                onChange={(e) => setReason(e.target.value)} style={{ flex: 1, minWidth: 220 }} />
              {actions.includes("reject") && approver && (
                <button disabled={busy || !reason.trim()}
                  onClick={() => run(`/api/farmconnect/staff/drivers/${id}/decision/`, { approve: false, reason }, "Driver not accepted.")}>Reject driver</button>
              )}
              {actions.includes("suspend") && (
                <button disabled={busy || !reason.trim()}
                  onClick={() => run(`/api/farmconnect/staff/drivers/${id}/suspend/`, { reason }, "Driver suspended.")}>Suspend driver</button>
              )}
            </div>
          )}
          {actions.includes("reinstate") && (
            <div><button disabled={busy} onClick={() => run(`/api/farmconnect/staff/drivers/${id}/reinstate/`, {}, "Driver reinstated.")}>Reinstate driver</button></div>
          )}
        </div>
      )}
    </div>
  );
}
