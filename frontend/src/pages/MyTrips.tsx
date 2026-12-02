import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../api";
import TripForm, { tripFormFrom } from "../components/TripForm";
import { useData } from "../components/useData";
import { nzDateTime, RIDES_NOTICE, seatsLeftText, shareText, TRIP_LABELS, tripTone } from "../farmconnect";
import type { DriverMe, DriverTrip, JobSearchPage, Region } from "../types";
import { CarOnRoad, EmptyState, PageHero } from "../components/illustrations";

/** A driver's own trips and the "Offer a ride" form (task F.5). */
export default function MyTrips() {
  const navigate = useNavigate();
  const { data, error } = useData<DriverTrip[]>("/api/farmconnect/me/trips/");
  const driver = useData<DriverMe>("/api/farmconnect/me/driver/");
  const regions = useData<Region[]>("/api/farmconnect/regions/?all=1");
  const jobs = useData<JobSearchPage>("/api/farmconnect/jobs/");
  const [offering, setOffering] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  const cars = driver.data?.vehicles.filter((v) => v.current) ?? [];
  const canOffer = !!driver.data?.can_publish_trips;

  async function create(body: Record<string, unknown>) {
    setBusy(true);
    setProblem("");
    try {
      const trip = await api<DriverTrip>("/api/farmconnect/me/trips/", { method: "POST", body });
      navigate(`/student/trips/${trip.id}`);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const upcoming = data?.filter((t) => t.status === "published") ?? [];
  const past = data?.filter((t) => t.status !== "published") ?? [];

  return (
    <div className="grid" style={{ maxWidth: 900 }}>
      <p className="small"><Link to="/student/driving">← Driving</Link></p>
      <PageHero title="My trips" tone="sky" art={<CarOnRoad />}>
        <p>Rides you offer, and the seat requests on them.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{RIDES_NOTICE}</p>
      {error && <p className="error">{error}</p>}
      {problem && <p className="error" role="alert">{problem}</p>}

      {driver.data && !canOffer && (
        <div className="card">
          <p style={{ marginTop: 0 }}>Before you can offer rides:</p>
          <ul style={{ marginBottom: 0 }}>{driver.data.why_not.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      )}

      {canOffer && !offering && <div><button className="primary" onClick={() => setOffering(true)}>Offer a ride</button></div>}
      {canOffer && offering && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Offer a ride</h2>
          <TripForm initial={tripFormFrom(null)} regions={regions.data ?? []} cars={cars} jobs={jobs.data?.results ?? []}
            busy={busy} submitLabel="Publish ride" onSubmit={create} onCancel={() => setOffering(false)} />
        </div>
      )}

      {!data && !error && <p className="muted">Loading…</p>}
      {data && data.length === 0 && <EmptyState><p>You have not offered a ride yet.</p></EmptyState>}
      {upcoming.length > 0 && <h2 style={{ margin: "8px 0 0" }}>Published</h2>}
      {upcoming.map((t) => <TripRow key={t.id} t={t} />)}
      {past.length > 0 && <h2 style={{ margin: "8px 0 0" }}>Finished or cancelled</h2>}
      {past.map((t) => <TripRow key={t.id} t={t} />)}
    </div>
  );
}

function TripRow({ t }: { t: DriverTrip }) {
  const waiting = t.bookings.filter((b) => b.status === "pending").length;
  return (
    <div className="card">
      <div className="row">
        <h3 style={{ margin: 0, marginRight: "auto", fontSize: "1.1rem" }}>
          <Link to={`/student/trips/${t.id}`}>{t.origin_name} → {t.destination_name}</Link>
        </h3>
        {waiting > 0 && <span className="pill needs">{waiting === 1 ? "1 request waiting" : `${waiting} requests waiting`}</span>}
        <span className={`pill ${tripTone(t.status)}`}>{TRIP_LABELS[t.status]}</span>
      </div>
      <p style={{ margin: "6px 0 0" }}>Leaves {nzDateTime(t.departs_at)}</p>
      <p className="small" style={{ margin: "4px 0 0" }}>
        {t.seats_offered} seats · {seatsLeftText(t.seats_left)} · {t.free ? "Free ride" : shareText(t.share_per_seat)}
      </p>
    </div>
  );
}
