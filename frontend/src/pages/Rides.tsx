import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useData } from "../components/useData";
import { bookingTone, nzDateTime, RIDES_NOTICE, SHARE_NOTE, seatsLeftText, shareText, tripSearchQuery } from "../farmconnect";
import type { Region, TripSearchPage } from "../types";
import { CarOnRoad, EmptyState, PageHero } from "../components/illustrations";

/** Ride search for students (task F.5). Only published trips that have not left yet are listed. */
export default function Rides() {
  const [params, setParams] = useSearchParams();
  const filters = {
    from: params.get("from") ?? "",
    to: params.get("to") ?? "",
    date: params.get("date") ?? "",
    page: Number(params.get("page") ?? 1) || 1,
  };
  const [form, setForm] = useState(filters);
  const regions = useData<Region[]>("/api/farmconnect/regions/?all=1");
  const { data, error } = useData<TripSearchPage>(`/api/farmconnect/trips/${tripSearchQuery(filters)}`);

  function go(next: typeof filters) {
    setParams(new URLSearchParams(tripSearchQuery(next).slice(1)));
  }

  function search(e: FormEvent) {
    e.preventDefault();
    go({ ...form, page: 1 });
  }

  function clear() {
    const empty = { from: "", to: "", date: "", page: 1 };
    setForm(empty);
    go(empty);
  }

  return (
    <div className="grid" style={{ maxWidth: 900 }}>
      <PageHero title="Rides" tone="sky" art={<CarOnRoad />}>
        <p>Share a ride to farm work with a checked student driver.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{RIDES_NOTICE}</p>
      <p className="small" style={{ margin: 0 }}><Link to="/student/bookings">My rides</Link></p>

      <form className="card" onSubmit={search} aria-label="Search rides">
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: "0 10px" }}>
          <div>
            <label htmlFor="r-from">From</label>
            <select id="r-from" value={form.from} onChange={(e) => setForm({ ...form, from: e.target.value })} style={{ width: "100%" }}>
              <option value="">Anywhere</option>
              {regions.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="r-to">To</label>
            <select id="r-to" value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })} style={{ width: "100%" }}>
              <option value="">Anywhere</option>
              {regions.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="r-date">Date</label>
            <input id="r-date" type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} style={{ width: "100%" }} />
          </div>
        </div>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="primary" type="submit">Search</button>
          <button type="button" onClick={clear}>Clear</button>
        </div>
      </form>

      {error && <p className="error" role="alert">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && <p className="muted small" style={{ margin: 0 }} role="status">{data.count === 1 ? "1 ride" : `${data.count} rides`}</p>}
      {data && data.results.length === 0 && <EmptyState><p>No rides match. Try another date or fewer filters.</p></EmptyState>}

      {data?.results.map((t) => (
        <div key={t.id} className="card">
          <div className="row">
            <h2 style={{ margin: 0, marginRight: "auto", fontSize: "1.15rem" }}>
              <Link to={`/rides/${t.id}`}>{t.origin_name} → {t.destination_name}</Link>
            </h2>
            {t.is_mine && <span className="pill">Your ride</span>}
            {t.my_booking && <span className={`pill ${bookingTone(t.my_booking.status)}`}>{t.my_booking.status_label}</span>}
            <span className={`pill ${t.seats_left > 0 ? "ok" : ""}`}>{seatsLeftText(t.seats_left)}</span>
          </div>
          <p style={{ margin: "6px 0 0" }}>Leaves {nzDateTime(t.departs_at)}{t.returns_at ? ` · back ${nzDateTime(t.returns_at)}` : ""}</p>
          <p className="small" style={{ margin: "4px 0 0" }}>
            Pick-up: {t.pickup} · Drop-off: {t.dropoff}
          </p>
          <p className="small" style={{ margin: "4px 0 0" }}>
            Driver {t.driver.first_name}{t.driver.public_username ? ` (${t.driver.public_username})` : ""} · {t.car.make} {t.car.model}, {t.car.colour}
          </p>
          <p className="small" style={{ margin: "4px 0 0" }}>
            {t.free ? "Free ride" : <>{shareText(t.share_per_seat)} <span className="muted">({SHARE_NOTE})</span></>}
          </p>
          {t.job && <p className="muted small" style={{ margin: "4px 0 0" }}>For the job: <Link to={`/jobs/${t.job.id}`}>{t.job.title}</Link></p>}
        </div>
      ))}

      {data && data.pages > 1 && (
        <div className="row">
          <button disabled={filters.page <= 1} onClick={() => go({ ...filters, page: filters.page - 1 })}>Previous</button>
          <span className="muted">Page {data.page} of {data.pages}</span>
          <button disabled={filters.page >= data.pages} onClick={() => go({ ...filters, page: filters.page + 1 })}>Next</button>
        </div>
      )}
    </div>
  );
}
