import { useState, type FormEvent } from "react";

import { isoToNzLocal, nzLocalToIso, tripProblem, type TripForm as Form } from "../farmconnect";
import type { DriverTrip, JobCard, Region, VehicleMe } from "../types";

/** Empty form, or the values of an existing trip (times shown in New Zealand time). */
export function tripFormFrom(trip?: DriverTrip | null): Form {
  if (!trip) {
    return { origin: "", destination: "", date: "", time: "", return_date: "", return_time: "", pickup: "", dropoff: "",
      vehicle: "", seats: "", free: false, share: "", job: "", notes: "" };
  }
  const go = isoToNzLocal(trip.departs_at);
  const back = isoToNzLocal(trip.returns_at);
  return {
    origin: String(trip.origin), destination: String(trip.destination), date: go.date, time: go.time,
    return_date: back.date, return_time: back.time, pickup: trip.pickup, dropoff: trip.dropoff, vehicle: trip.vehicle,
    seats: String(trip.seats_offered), free: trip.free, share: trip.share_per_seat ?? "", job: trip.job?.id ?? "", notes: trip.notes,
  };
}

/** The body the API expects. */
export function tripBody(f: Form): Record<string, unknown> {
  return {
    origin: Number(f.origin),
    destination: Number(f.destination),
    departs_at: nzLocalToIso(f.date, f.time),
    returns_at: f.return_date || f.return_time ? nzLocalToIso(f.return_date, f.return_time) : null,
    pickup: f.pickup.trim(),
    dropoff: f.dropoff.trim(),
    vehicle: f.vehicle,
    seats_offered: Number(f.seats),
    share_per_seat: f.free ? null : f.share.trim(),
    job: f.job || null,
    notes: f.notes.trim(),
  };
}

interface Props {
  initial: Form;
  regions: Region[];
  cars: VehicleMe[];
  jobs: JobCard[];
  busy: boolean;
  submitLabel: string;
  /** Share cannot change once a seat is accepted (the server also refuses). */
  shareLocked?: boolean;
  onSubmit: (body: Record<string, unknown>) => void;
  onCancel?: () => void;
}

/** Offer a ride or change one (task F.5). Times are entered in New Zealand time. */
export default function TripForm({ initial, regions, cars, jobs, busy, submitLabel, shareLocked, onSubmit, onCancel }: Props) {
  const [f, setF] = useState<Form>(initial);
  const [problem, setProblem] = useState("");
  const car = cars.find((c) => c.id === f.vehicle) ?? null;
  const set = (k: keyof Form) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  function submit(e: FormEvent) {
    e.preventDefault();
    const p = tripProblem(f, car ? car.passenger_seats : null);
    setProblem(p);
    if (!p) onSubmit(tripBody(f));
  }

  const grid = { gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: "0 10px" };
  return (
    <form className="grid" onSubmit={submit} noValidate aria-label={submitLabel}>
      <div className="grid" style={grid}>
        <div>
          <label htmlFor="t-from">From</label>
          <select id="t-from" value={f.origin} onChange={set("origin")} style={{ width: "100%" }}>
            <option value="">Choose…</option>
            {regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="t-to">To</label>
          <select id="t-to" value={f.destination} onChange={set("destination")} style={{ width: "100%" }}>
            <option value="">Choose…</option>
            {regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="t-date">Date you leave</label>
          <input id="t-date" type="date" value={f.date} onChange={set("date")} style={{ width: "100%" }} />
        </div>
        <div>
          <label htmlFor="t-time">Time you leave (NZ time)</label>
          <input id="t-time" type="time" value={f.time} onChange={set("time")} style={{ width: "100%" }} />
        </div>
        <div>
          <label htmlFor="t-rdate">Return date (optional)</label>
          <input id="t-rdate" type="date" value={f.return_date} onChange={set("return_date")} style={{ width: "100%" }} />
        </div>
        <div>
          <label htmlFor="t-rtime">Return time (optional)</label>
          <input id="t-rtime" type="time" value={f.return_time} onChange={set("return_time")} style={{ width: "100%" }} />
        </div>
      </div>
      <div className="grid" style={grid}>
        <div>
          <label htmlFor="t-pickup">Pick-up place</label>
          <input id="t-pickup" value={f.pickup} onChange={set("pickup")} maxLength={200} placeholder="For example: Britomart, Queen St side" style={{ width: "100%" }} />
        </div>
        <div>
          <label htmlFor="t-dropoff">Drop-off place</label>
          <input id="t-dropoff" value={f.dropoff} onChange={set("dropoff")} maxLength={200} placeholder="For example: the orchard gate" style={{ width: "100%" }} />
        </div>
        <div>
          <label htmlFor="t-car">Car</label>
          <select id="t-car" value={f.vehicle} onChange={set("vehicle")} style={{ width: "100%" }}>
            <option value="">Choose…</option>
            {cars.map((c) => <option key={c.id} value={c.id}>{c.make} {c.model}, {c.colour} ({c.passenger_seats} seats)</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="t-seats">Seats offered</label>
          <input id="t-seats" type="number" min={1} max={car?.passenger_seats ?? 7} value={f.seats} onChange={set("seats")} style={{ width: "100%" }} />
        </div>
      </div>
      {cars.length === 0 && <p className="error" style={{ margin: 0 }}>You need a checked car with current registration, WoF and insurance.</p>}
      <fieldset style={{ border: "1px solid var(--line)", borderRadius: 8, padding: "8px 12px" }} disabled={shareLocked}>
        <legend>Cost for passengers</legend>
        <label className="row" style={{ gap: 6 }}>
          <input type="radio" name="t-cost" checked={f.free} onChange={() => setF({ ...f, free: true })} /> Free ride
        </label>
        <label className="row" style={{ gap: 6 }}>
          <input type="radio" name="t-cost" checked={!f.free} onChange={() => setF({ ...f, free: false })} /> A share per seat (NZ$)
        </label>
        {!f.free && (
          <input aria-label="Share per seat in NZ dollars" type="number" min={1} max={200} step="0.5" value={f.share} onChange={set("share")} style={{ maxWidth: 160 }} />
        )}
        {shareLocked && <p className="muted small" style={{ margin: "4px 0 0" }}>The share cannot change after a seat is accepted.</p>}
      </fieldset>
      <div>
        <label htmlFor="t-job">Farm job this ride is for (optional)</label>
        <select id="t-job" value={f.job} onChange={set("job")} style={{ width: "100%" }}>
          <option value="">None</option>
          {jobs.map((j) => <option key={j.id} value={j.id}>{j.title} · {j.farm_name}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor="t-notes">Notes for passengers (optional)</label>
        <textarea id="t-notes" value={f.notes} onChange={set("notes")} maxLength={500} rows={3} style={{ width: "100%" }} />
      </div>
      {problem && <p className="error" role="alert" style={{ margin: 0 }}>{problem}</p>}
      <div className="row">
        <button className="primary" type="submit" disabled={busy}>{submitLabel}</button>
        {onCancel && <button type="button" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
