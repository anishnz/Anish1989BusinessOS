import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, when } from "../api";
import { useAuth } from "../auth";
import { useData } from "../components/useData";
import { bookingTone, money, nzDateTime, PAYMENT_LABELS, seatsLeftText, shareText, TRIP_LABELS, tripTone } from "../farmconnect";
import type { StaffTrip } from "../types";

/** One trip for staff: details, bookings (no phone numbers) and cancel (task F.5). */
export default function TripDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const { data: trip, error, setData } = useData<StaffTrip>(`/api/farmconnect/staff/trips/${id}/`);
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");

  async function cancel() {
    setBusy(true);
    setProblem("");
    try {
      setData(await api<StaffTrip>(`/api/farmconnect/staff/trips/${id}/cancel/`, { method: "POST", body: { reason: reason.trim() } }));
      setSaved("Trip cancelled. The driver and passengers get an email.");
      setCancelling(false);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  if (error) return <div className="grid"><p className="small"><Link to="/trips">← Trips</Link></p><p className="error">{error}</p></div>;
  if (!trip) return <p className="muted">Loading…</p>;

  return (
    <div className="grid" style={{ maxWidth: 950 }}>
      <p className="small"><Link to="/trips">← Trips</Link></p>
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>{trip.origin_name} → {trip.destination_name}</h1>
        <span className={`pill ${tripTone(trip.status)}`}>{TRIP_LABELS[trip.status]}</span>
      </div>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}
      <div className="card">
        <table>
          <tbody>
            <tr><th scope="row">Leaves</th><td>{nzDateTime(trip.departs_at)} (NZ time)</td></tr>
            {trip.returns_at && <tr><th scope="row">Comes back</th><td>{nzDateTime(trip.returns_at)}</td></tr>}
            <tr><th scope="row">Pick-up</th><td>{trip.pickup}</td></tr>
            <tr><th scope="row">Drop-off</th><td>{trip.dropoff}</td></tr>
            <tr><th scope="row">Driver</th><td>{trip.driver.first_name}{trip.driver.public_username ? ` (${trip.driver.public_username})` : ""}</td></tr>
            <tr><th scope="row">Car</th><td>{trip.car.make} {trip.car.model}, {trip.car.colour}</td></tr>
            <tr><th scope="row">Seats</th><td>{trip.seats_offered} · {seatsLeftText(trip.seats_left)}</td></tr>
            <tr><th scope="row">Cost</th><td>{trip.free ? "Free ride" : shareText(trip.share_per_seat)}</td></tr>
            {trip.job && <tr><th scope="row">Farm job</th><td><Link to={`/farm-jobs/${trip.job.id}`}>{trip.job.title}</Link></td></tr>}
            {trip.notes && <tr><th scope="row">Notes</th><td>{trip.notes}</td></tr>}
            {trip.cancel_reason && <tr><th scope="row">Cancel reason</th><td>{trip.cancel_reason}</td></tr>}
          </tbody>
        </table>
        {can("farmconnect.edit") && trip.status === "published" && (
          cancelling ? (
            <div className="grid" style={{ gap: 6, marginTop: 10 }}>
              <label htmlFor="st-cancel">Why is FarmConnect cancelling this trip? (the driver and passengers see this)</label>
              <input id="st-cancel" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
              <div className="row" style={{ gap: 6 }}>
                <button disabled={busy || reason.trim().length < 3} onClick={cancel}>Yes, cancel the trip</button>
                <button onClick={() => setCancelling(false)}>No</button>
              </div>
            </div>
          ) : (
            <div style={{ marginTop: 10 }}><button onClick={() => setCancelling(true)}>Cancel trip</button></div>
          )
        )}
      </div>

      <div className="card table-wrap">
        <h2 style={{ marginTop: 0 }}>Bookings</h2>
        {(trip.bookings ?? []).length === 0 ? <p className="muted" style={{ margin: 0 }}>No bookings.</p> : (
          <table>
            <thead><tr><th>Passenger</th><th>Seats</th><th>Asked</th><th>Status</th><th>Payment</th></tr></thead>
            <tbody>
              {trip.bookings!.map((b) => (
                <tr key={b.id}>
                  <td>{b.passenger.first_name}{b.passenger.public_username ? <div className="muted small">{b.passenger.public_username}</div> : null}</td>
                  <td>{b.seats}</td>
                  <td>{when(b.requested_at)}</td>
                  <td>
                    <span className={`pill ${bookingTone(b.status)}`}>{b.status_label}</span>
                    {b.late_cancel && <div className="small">Late cancel</div>}
                    {b.cancel_reason && <div className="small">{b.cancel_reason}</div>}
                  </td>
                  <td>{PAYMENT_LABELS[b.payment_status]}{b.total ? <div className="muted small">{money(b.total)}</div> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
