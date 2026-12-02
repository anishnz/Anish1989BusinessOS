import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, when } from "../api";
import TripForm, { tripFormFrom } from "../components/TripForm";
import { useData } from "../components/useData";
import {
  bookingTone, driverBookingActions, driverTripActions, money, nzDateTime, PAYMENT_LABELS, PAYMENT_METHODS, RIDES_NOTICE,
  seatsLeftText, shareText, TRIP_LABELS, tripTone,
} from "../farmconnect";
import type { DriverBooking, DriverMe, DriverTrip, JobSearchPage, PaymentMethod, Region } from "../types";

/** One of the driver's own trips: change, cancel, requests, passengers, complete (task F.5). */
export default function MyTripDetail() {
  const { id } = useParams();
  const { data: trip, error, setData } = useData<DriverTrip>(`/api/farmconnect/me/trips/${id}/`);
  const driver = useData<DriverMe>("/api/farmconnect/me/driver/");
  const regions = useData<Region[]>("/api/farmconnect/regions/?all=1");
  const jobs = useData<JobSearchPage>("/api/farmconnect/jobs/");
  const [editing, setEditing] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [tripReason, setTripReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");

  async function run(work: () => Promise<DriverTrip | unknown>, done: string) {
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      await work();
      setData(await api<DriverTrip>(`/api/farmconnect/me/trips/${id}/`));
      setSaved(done);
      return true;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (error) return <div className="grid"><p className="small"><Link to="/student/trips">← My trips</Link></p><p className="error">{error}</p></div>;
  if (!trip) return <p className="muted">Loading…</p>;

  const actions = driverTripActions(trip);
  const cars = driver.data?.vehicles.filter((v) => v.current || v.id === trip.vehicle) ?? [];
  const hasAccepted = trip.bookings.some((b) => b.status === "accepted");
  const pending = trip.bookings.filter((b) => b.status === "pending");
  const others = trip.bookings.filter((b) => b.status !== "pending");

  return (
    <div className="grid" style={{ maxWidth: 950 }}>
      <p className="small"><Link to="/student/trips">← My trips</Link></p>
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>{trip.origin_name} → {trip.destination_name}</h1>
        <span className={`pill ${tripTone(trip.status)}`}>{TRIP_LABELS[trip.status]}</span>
      </div>
      <p className="notice" style={{ margin: 0 }}>{RIDES_NOTICE}</p>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      <div className="card">
        <p style={{ marginTop: 0 }}>Leaves {nzDateTime(trip.departs_at)}{trip.returns_at ? ` · back ${nzDateTime(trip.returns_at)}` : ""} (NZ time)</p>
        <p className="small">Pick-up: {trip.pickup} · Drop-off: {trip.dropoff}</p>
        <p className="small">{trip.car.make} {trip.car.model}, {trip.car.colour} · {trip.seats_offered} seats · {seatsLeftText(trip.seats_left)}</p>
        <p className="small" style={{ marginBottom: 0 }}>{trip.free ? "Free ride" : shareText(trip.share_per_seat)}{trip.job ? ` · for ${trip.job.title}` : ""}</p>
        {trip.notes && <p className="small" style={{ marginBottom: 0 }}>{trip.notes}</p>}
        {trip.status === "cancelled" && trip.cancel_reason && <p className="small" style={{ marginBottom: 0 }}>Cancelled: {trip.cancel_reason}</p>}
        <div className="row" style={{ marginTop: 10 }}>
          {actions.includes("edit") && !editing && <button onClick={() => setEditing(true)}>Change ride</button>}
          {actions.includes("cancel") && !cancelling && <button onClick={() => setCancelling(true)}>Cancel ride</button>}
          {actions.includes("complete") && (
            <button className="primary" disabled={busy}
              onClick={() => run(() => api(`/api/farmconnect/me/trips/${id}/complete/`, { method: "POST" }), "Ride marked as done. Check who came below.")}>
              Mark ride as done
            </button>
          )}
        </div>
        {cancelling && (
          <div className="grid" style={{ gap: 6, marginTop: 10 }}>
            <label htmlFor="t-cancel">Why are you cancelling? (passengers see this and get an email)</label>
            <input id="t-cancel" value={tripReason} onChange={(e) => setTripReason(e.target.value)} maxLength={300} />
            <div className="row" style={{ gap: 6 }}>
              <button disabled={busy || tripReason.trim().length < 3}
                onClick={async () => {
                  if (await run(() => api(`/api/farmconnect/me/trips/${id}/cancel/`, { method: "POST", body: { reason: tripReason.trim() } }), "Ride cancelled. We told your passengers.")) {
                    setCancelling(false);
                  }
                }}>Yes, cancel the ride</button>
              <button onClick={() => setCancelling(false)}>No</button>
            </div>
          </div>
        )}
      </div>

      {editing && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Change ride</h2>
          <p className="muted small">If you change the time or places, passengers get an email.</p>
          <TripForm initial={tripFormFrom(trip)} regions={regions.data ?? []} cars={cars} jobs={jobs.data?.results ?? []} busy={busy}
            submitLabel="Save changes" shareLocked={hasAccepted} onCancel={() => setEditing(false)}
            onSubmit={async (body) => {
              const b = { ...body };
              if (hasAccepted) delete b.share_per_seat;
              if (await run(() => api(`/api/farmconnect/me/trips/${id}/`, { method: "PATCH", body: b }), "Saved.")) setEditing(false);
            }} />
        </div>
      )}

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Requests waiting</h2>
        {pending.length === 0 && <p className="muted" style={{ margin: 0 }}>No requests waiting.</p>}
        {pending.map((b) => <BookingRow key={b.id} b={b} trip={trip} busy={busy} run={run} />)}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>Passengers and past requests</h2>
        {others.length === 0 && <p className="muted" style={{ margin: 0 }}>None yet.</p>}
        {others.map((b) => <BookingRow key={b.id} b={b} trip={trip} busy={busy} run={run} />)}
      </div>
    </div>
  );
}

function BookingRow({ b, trip, busy, run }: {
  b: DriverBooking;
  trip: DriverTrip;
  busy: boolean;
  run: (work: () => Promise<unknown>, done: string) => Promise<boolean>;
}) {
  const [reason, setReason] = useState("");
  const [mode, setMode] = useState<"" | "reject" | "cancel">("");
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const actions = driverBookingActions(b, trip);
  const who = `${b.passenger.first_name}${b.passenger.public_username ? ` (${b.passenger.public_username})` : ""}`;
  const base = `/api/farmconnect/me/trip-bookings/${b.id}`;

  return (
    <div className="grid" style={{ gap: 6, borderTop: "1px solid var(--line)", padding: "10px 0" }}>
      <div className="row">
        <strong style={{ marginRight: "auto" }}>{who} · {b.seats === 1 ? "1 seat" : `${b.seats} seats`}</strong>
        <span className={`pill ${bookingTone(b.status)}`}>{b.status_label}</span>
      </div>
      <span className="muted small">Asked {when(b.requested_at)}</span>
      {b.note && <span className="small">Note: {b.note}</span>}
      {b.contact && <span>Mobile: <a href={`tel:${b.contact.replace(/\s/g, "")}`}>{b.contact}</a></span>}
      {b.total && <span className="small">Total {money(b.total)} · {PAYMENT_LABELS[b.payment_status]}</span>}
      {!b.total && b.payment_status !== "not_needed" && <span className="small">{PAYMENT_LABELS[b.payment_status]}</span>}
      {b.status === "cancelled" && (
        <span className="small">Cancelled by {b.cancelled_by === "passenger" ? "the passenger" : b.cancelled_by === "driver" ? "you" : "FarmConnect"}
          {b.late_cancel ? " (late, within 12 hours)" : ""}{b.cancel_reason ? `: ${b.cancel_reason}` : ""}</span>
      )}

      <div className="row" style={{ gap: 6 }}>
        {actions.includes("decide") && mode === "" && (
          <>
            <button className="small primary" disabled={busy}
              onClick={() => run(() => api(`${base}/decision/`, { method: "POST", body: { accept: true } }), `Accepted ${who}.`)}>Accept</button>
            <button className="small" disabled={busy} onClick={() => setMode("reject")}>Decline</button>
          </>
        )}
        {actions.includes("cancel") && mode === "" && <button className="small" disabled={busy} onClick={() => setMode("cancel")}>Cancel this booking</button>}
        {actions.includes("attendance") && (
          b.status === "completed" ? (
            <button className="small" disabled={busy}
              onClick={() => run(() => api(`${base}/attendance/`, { method: "POST", body: { status: "no_show" } }), `${who} marked as did not come.`)}>Mark as did not come</button>
          ) : (
            <button className="small" disabled={busy}
              onClick={() => run(() => api(`${base}/attendance/`, { method: "POST", body: { status: "completed" } }), `${who} marked as came.`)}>Mark as came</button>
          )
        )}
        {actions.includes("payment") && (b.payment_status === "not_paid" ? (
          <>
            <label className="sr-only" htmlFor={`pm-${b.id}`}>How they paid</label>
            <select id={`pm-${b.id}`} value={method} onChange={(e) => setMethod(e.target.value as PaymentMethod)}>
              {PAYMENT_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
            <button className="small" disabled={busy}
              onClick={() => run(() => api(`${base}/payment/`, { method: "POST", body: { status: "paid", method } }), "Marked as paid.")}>Mark as paid</button>
          </>
        ) : (
          <button className="small" disabled={busy}
            onClick={() => run(() => api(`${base}/payment/`, { method: "POST", body: { status: "not_paid" } }), "Marked as not paid.")}>Mark as not paid</button>
        ))}
      </div>

      {mode !== "" && (
        <div className="grid" style={{ gap: 6 }}>
          <label htmlFor={`r-${b.id}`}>{mode === "reject" ? "A short note for the passenger (optional)" : "Why are you cancelling? (the passenger sees this)"}</label>
          <input id={`r-${b.id}`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
          <div className="row" style={{ gap: 6 }}>
            <button className="small" disabled={busy || (mode === "cancel" && reason.trim().length < 3)}
              onClick={async () => {
                const ok = mode === "reject"
                  ? await run(() => api(`${base}/decision/`, { method: "POST", body: { accept: false, reason: reason.trim() } }), `Declined ${who}.`)
                  : await run(() => api(`${base}/cancel/`, { method: "POST", body: { reason: reason.trim() } }), `Cancelled ${who}'s booking.`);
                if (ok) { setMode(""); setReason(""); }
              }}>{mode === "reject" ? "Decline request" : "Yes, cancel"}</button>
            <button className="small" onClick={() => { setMode(""); setReason(""); }}>Back</button>
          </div>
        </div>
      )}
    </div>
  );
}
