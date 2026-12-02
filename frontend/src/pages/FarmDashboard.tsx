import { useState } from "react";
import { Link } from "react-router-dom";

import { BarList, ChartCard, ColumnChart, LineChart, StatTile } from "../components/charts";
import { PageHero, Students as StudentsArt } from "../components/illustrations";
import { useData } from "../components/useData";
import {
  APPLICATION_LABELS, BOOKING_LABELS, countBars, DRIVER_LABELS, nzDateTime, PAYMENT_LABELS, percentText, STUDENT_STATUS_LABELS,
  sumCounts, toNumbers, VEHICLE_LABELS, weekLabel,
} from "../farmconnect";
import type { StaffDashboard } from "../types";

const WEEK_CHOICES = [4, 12, 26] as const;
const hours = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

/** FarmConnect staff dashboard: students, drivers, jobs and rides at a glance (task F.8a). Counts only, no names. */
export default function FarmDashboard() {
  const [weeks, setWeeks] = useState<number>(12);
  const { data, error } = useData<StaffDashboard>(`/api/farmconnect/staff/dashboard/?weeks=${weeks}`);

  const header = (
    <>
      <PageHero title="FarmConnect dashboard" art={<StudentsArt />}>
        <p>Students, drivers, farm jobs and rides at a glance. Numbers only; open a list to see the people.</p>
      </PageHero>
      <div className="row">
        <span className="muted small" style={{ marginRight: "auto" }}>{data ? `Updated ${nzDateTime(data.as_of)} (NZ time)` : " "}</span>
        <span className="muted small" id="weeks-label">Show</span>
        <div className="seg" role="group" aria-labelledby="weeks-label">
          {WEEK_CHOICES.map((w) => (
            <button key={w} type="button" aria-pressed={weeks === w} onClick={() => setWeeks(w)}>{w} weeks</button>
          ))}
        </div>
      </div>
    </>
  );

  if (error) return <div className="grid">{header}<p className="error">{error}</p></div>;
  if (!data) return <div className="grid">{header}<p className="muted">Loading the numbers…</p></div>;

  const labels = data.weeks.map(weekLabel);
  const { students: st, drivers: dr, jobs, rides, hours: hr } = data;
  const last = labels.length - 1;
  const ridesThisWeek = last >= 0 ? (rides.trips_per_week.published[last] ?? 0) + (rides.trips_per_week.completed[last] ?? 0) : 0;

  const attention = [
    { n: st.ids_waiting, text: "student IDs waiting for a check", to: "/students?status=under_review" },
    { n: st.ids_expiring_30_days, text: "student IDs run out in the next 30 days", to: "/students?status=approved" },
    { n: dr.by_status.under_review ?? 0, text: "drivers waiting for a check", to: "/drivers?status=under_review" },
    { n: dr.cars_by_status.under_review ?? 0, text: "cars waiting for a check", to: "/drivers" },
    { n: dr.licences_expiring_30_days, text: "driver licences run out in the next 30 days", to: "/drivers" },
    { n: dr.cars_rego_or_wof_expiring_30_days, text: "cars with rego or WoF running out in the next 30 days", to: "/drivers" },
    { n: rides.bookings_by_status.pending ?? 0, text: "seat requests waiting for a driver", to: "/trips?status=published" },
  ].filter((a) => a.n > 0);

  return (
    <div className="grid">
      {header}

      <div className="tiles compact">
        <StatTile label="Verified students" value={st.by_status.approved ?? 0} note={`${sumCounts(st.by_status)} students in all`} to="/students?status=approved" />
        <StatTile label="Student IDs waiting" value={st.ids_waiting} tone={st.ids_waiting ? "needs" : ""} note="to check" to="/students?status=under_review" />
        <StatTile label="Drivers who can offer rides" value={dr.can_offer_rides} note={`${dr.by_status.approved ?? 0} approved drivers`} to="/drivers" />
        <StatTile label="Open farm jobs" value={jobs.open} note={`${sumCounts(jobs.applications_by_status)} applications in all`} to="/farm-jobs" />
        <StatTile label="Rides this week" value={ridesThisWeek} note="published or completed" to="/trips" />
        <StatTile label="Seat fill rate" value={percentText(rides.fill_rate_percent)} note="booked ÷ offered, completed rides" />
      </div>

      <div className="dash-grid">
        <ChartCard title="Needs attention">
          {attention.length === 0 ? <p className="muted">Nothing needs attention right now.</p> : (
            <ul className="attention">
              {attention.map((a) => (
                <li key={a.text}><span className="count">{a.n}</span><Link to={a.to}>{a.text}</Link></li>
              ))}
            </ul>
          )}
        </ChartCard>

        <ChartCard title="Students by status" note="Every FarmConnect account today.">
          <BarList title="Students by status" items={countBars(st.by_status, STUDENT_STATUS_LABELS)} hideZero />
        </ChartCard>

        <ChartCard title="New and verified students per week" wide>
          <ColumnChart title="New and verified students per week" desc={`Students who joined and students verified in each of the last ${labels.length} weeks.`}
            labels={labels} series={[
              { name: "Joined", values: st.joined_per_week, slot: 1 },
              { name: "Verified", values: st.verified_per_week, slot: 2 },
            ]} />
        </ChartCard>

        <ChartCard title="Rides per week" note="By the week the ride leaves." wide>
          <ColumnChart stacked title="Rides per week" desc="Completed, published and cancelled rides in each week, stacked."
            labels={labels} series={[
              { name: "Completed", values: rides.trips_per_week.completed, slot: 1 },
              { name: "Published", values: rides.trips_per_week.published, slot: 3 },
              { name: "Cancelled", values: rides.trips_per_week.cancelled, slot: 2 },
            ]} />
        </ChartCard>

        <ChartCard title="Seats offered and booked per week" note={`Fill rate on completed rides: ${percentText(rides.fill_rate_percent)}.`} wide>
          <ColumnChart title="Seats offered and booked per week" desc="Columns are seats offered; the line is seats booked (accepted, completed or did not come)."
            labels={labels} series={[{ name: "Seats offered", values: rides.seats_offered_per_week, slot: 1 }]}
            line={{ name: "Seats booked", values: rides.seats_booked_per_week, slot: 2 }} />
        </ChartCard>

        <ChartCard title="Applications by status" note={`${jobs.open} open jobs.`}>
          <BarList title="Applications by status" items={countBars(jobs.applications_by_status, APPLICATION_LABELS)} hideZero />
        </ChartCard>

        <ChartCard title="Applications per week">
          <ColumnChart title="Applications per week" desc="Farm job applications made in each week." labels={labels}
            series={[{ name: "Applications", values: jobs.applications_per_week, slot: 1 }]} />
        </ChartCard>

        <ChartCard title="Scheduled and actual hours per week" note="Hours staff recorded for all students." wide>
          <LineChart title="Scheduled and actual hours per week" desc="Total scheduled and actual hours recorded in each week." labels={labels} format={hours}
            series={[
              { name: "Scheduled", values: toNumbers(hr.scheduled_per_week), slot: 1 },
              { name: "Actual", values: toNumbers(hr.actual_per_week), slot: 2 },
            ]} />
        </ChartCard>

        <ChartCard title="Drivers and cars">
          <BarList title="Drivers by status" items={countBars(dr.by_status, DRIVER_LABELS)} hideZero />
          <h3 className="small muted" style={{ margin: "14px 0 8px" }}>Cars</h3>
          <BarList title="Cars by status" items={countBars(dr.cars_by_status, VEHICLE_LABELS)} hideZero />
        </ChartCard>

        <ChartCard title="Seat bookings" note={`${rides.no_shows} did not come · ${rides.late_cancels} late cancels`}>
          <BarList title="Seat bookings by status" items={countBars(rides.bookings_by_status, BOOKING_LABELS)} hideZero />
          <h3 className="small muted" style={{ margin: "14px 0 8px" }}>Shares (a record only; FarmConnect does not handle money)</h3>
          <BarList title="Bookings by payment" items={countBars(rides.payments, PAYMENT_LABELS)} hideZero />
        </ChartCard>

        <ChartCard title="Busiest routes" note="Rides in the chosen weeks." wide>
          {rides.top_routes.length === 0 ? <p className="muted">No rides yet.</p> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>From</th><th>To</th><th className="num">Rides</th></tr></thead>
                <tbody>{rides.top_routes.map((r) => <tr key={`${r.from}-${r.to}`}><td>{r.from}</td><td>{r.to}</td><td className="num">{r.trips}</td></tr>)}</tbody>
              </table>
            </div>
          )}
        </ChartCard>
      </div>
    </div>
  );
}
