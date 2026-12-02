import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { api } from "../api";
import { useData } from "../components/useData";
import {
  BOOKING_LABELS, bookingTone, MAX_SEATS_PER_REQUEST, nzDateTime, RIDES_NOTICE, SHARE_NOTE, seatsLeftText, shareText,
} from "../farmconnect";
import type { Booking, TripCard } from "../types";

/** One ride for a student: details and a request for 1–3 seats (task F.5). */
export default function RideDetail() {
  const { id } = useParams();
  const { data: trip, error, reload } = useData<TripCard>(`/api/farmconnect/trips/${id}/`);
  const [seats, setSeats] = useState(1);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");

  async function request(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      await api<Booking>(`/api/farmconnect/trips/${id}/bookings/`, { method: "POST", body: { seats, note: note.trim() } });
      setSaved("Request sent. The driver will accept or decline it, and we will email you.");
      setNote("");
      await reload();
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  if (error) return <div className="grid"><p className="small"><Link to="/rides">← Rides</Link></p><p className="error">{error}</p></div>;
  if (!trip) return <p className="muted">Loading…</p>;

  const maxSeats = Math.max(1, Math.min(MAX_SEATS_PER_REQUEST, trip.seats_left));
  const active = trip.my_booking && (trip.my_booking.status === "pending" || trip.my_booking.status === "accepted");

  return (
    <div className="grid" style={{ maxWidth: 800 }}>
      <p className="small"><Link to="/rides">← Rides</Link></p>
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>{trip.origin_name} → {trip.destination_name}</h1>
        <span className={`pill ${trip.seats_left > 0 ? "ok" : ""}`}>{seatsLeftText(trip.seats_left)}</span>
      </div>
      <p className="notice" style={{ margin: 0 }}>{RIDES_NOTICE}</p>

      <div className="card">
        <h2 style={{ marginTop: 0 }}>The ride</h2>
        <table>
          <tbody>
            <tr><th scope="row">Leaves</th><td>{nzDateTime(trip.departs_at)} (NZ time)</td></tr>
            {trip.returns_at && <tr><th scope="row">Comes back</th><td>{nzDateTime(trip.returns_at)}</td></tr>}
            <tr><th scope="row">Pick-up</th><td>{trip.pickup}</td></tr>
            <tr><th scope="row">Drop-off</th><td>{trip.dropoff}</td></tr>
            <tr><th scope="row">Driver</th><td>{trip.driver.first_name}{trip.driver.public_username ? ` (${trip.driver.public_username})` : ""}</td></tr>
            <tr><th scope="row">Car</th><td>{trip.car.make} {trip.car.model}, {trip.car.colour}</td></tr>
            <tr><th scope="row">Seats</th><td>{trip.seats_offered} offered · {seatsLeftText(trip.seats_left)}</td></tr>
            <tr>
              <th scope="row">Cost</th>
              <td>{trip.free ? "Free ride" : <>{shareText(trip.share_per_seat)}<div className="muted small">{SHARE_NOTE}</div></>}</td>
            </tr>
            {trip.job && <tr><th scope="row">Farm job</th><td><Link to={`/jobs/${trip.job.id}`}>{trip.job.title}</Link></td></tr>}
          </tbody>
        </table>
        {trip.notes && <p style={{ marginBottom: 0 }}>{trip.notes}</p>}
      </div>

      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      {trip.is_mine ? (
        <div className="card"><p style={{ margin: 0 }}>This is your ride. <Link to={`/student/trips/${trip.id}`}>Manage it in My trips</Link></p></div>
      ) : active ? (
        <div className="card">
          <p style={{ margin: 0 }}>
            You asked for {trip.my_booking!.seats === 1 ? "1 seat" : `${trip.my_booking!.seats} seats`}:{" "}
            <span className={`pill ${bookingTone(trip.my_booking!.status)}`}>{BOOKING_LABELS[trip.my_booking!.status]}</span>
          </p>
          <p className="small" style={{ marginBottom: 0 }}><Link to="/student/bookings">See it in My rides</Link></p>
        </div>
      ) : trip.seats_left > 0 ? (
        <form className="card grid" onSubmit={request} aria-label="Ask for seats">
          <h2 style={{ margin: 0 }}>Ask for a seat</h2>
          <div>
            <label htmlFor="b-seats">Seats</label>
            <select id="b-seats" value={seats} onChange={(e) => setSeats(Number(e.target.value))}>
              {Array.from({ length: maxSeats }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
            {!trip.free && <span className="muted small" style={{ marginLeft: 8 }}>{shareText(trip.share_per_seat, seats)}</span>}
          </div>
          <div>
            <label htmlFor="b-note">A short note to the driver (optional)</label>
            <textarea id="b-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} rows={3}
              placeholder="For example: I will bring one small bag." style={{ width: "100%" }} />
          </div>
          <p className="muted small" style={{ margin: 0 }}>The driver sees your first name and username. Phone numbers are shared only after the driver accepts.</p>
          <div><button className="primary" type="submit" disabled={busy}>Ask for {seats === 1 ? "1 seat" : `${seats} seats`}</button></div>
        </form>
      ) : (
        <div className="card"><p style={{ margin: 0 }}>This ride is full.</p></div>
      )}
    </div>
  );
}
