import { Link } from "react-router-dom";

import { BarList, ChartCard, ColumnChart, LineChart, StatTile } from "../components/charts";
import { CalendarClock, PageHero } from "../components/illustrations";
import { useData } from "../components/useData";
import {
  APPLICATION_LABELS, countBars, DRIVER_LABELS, moneyExact, nextExpiryText, percentText, sumCounts, toNumbers, weekLabel,
} from "../farmconnect";
import type { MyDashboard as MyDashboardData } from "../types";

const hours = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

/** A student's own numbers: hours, applications and rides; plus a driving section for drivers (task F.8a). */
export default function MyDashboard() {
  const { data, error } = useData<MyDashboardData>("/api/farmconnect/me/dashboard/");
  const hero = (
    <PageHero title="My dashboard" art={<CalendarClock />}>
      <p>Your hours, applications and rides in one place.</p>
    </PageHero>
  );
  if (error) return <div className="grid">{hero}<p className="error">{error}</p><p><Link to="/student">Go to My account</Link> to see the next step.</p></div>;
  if (!data) return <div className="grid">{hero}<p className="muted">Loading your numbers…</p></div>;

  const labels = data.weeks.map(weekLabel);
  const s = data.student;
  const d = data.driver;
  const desired = s.desired_weekly_hours !== null ? Number(s.desired_weekly_hours) : null;
  const hourSeries = [
    { name: "Scheduled", values: toNumbers(s.hours.scheduled_per_week), slot: 1 as const },
    { name: "Actual", values: toNumbers(s.hours.actual_per_week), slot: 2 as const },
    ...(desired !== null ? [{ name: "Wanted", values: labels.map(() => desired), slot: 3 as const }] : []),
  ];
  const applications = sumCounts(s.applications_by_status);

  return (
    <div className="grid">
      {hero}
      {s.status !== "approved" && (
        <p className="notice">Some things need a verified account. <Link to="/student">See your account</Link> for the next step.</p>
      )}

      <div className="tiles compact">
        <StatTile label="Free each week" value={`${hours(Number(s.available_hours_per_week))} h`} note="from your weekly times" to="/student/availability" />
        <StatTile label="Hours you want" value={desired !== null ? `${hours(desired)} h` : "–"} note="per week" to="/student/availability" />
        <StatTile label="Applications" value={applications} note={`${s.applications_by_status.accepted ?? 0} accepted`} to="/student/applications" />
        <StatTile label="Upcoming rides" value={s.rides.upcoming} note={s.rides.waiting ? `${s.rides.waiting} waiting for a driver` : "accepted seats"} to="/student/bookings" />
        <StatTile label="Rides taken" value={s.rides.completed} note={s.rides.no_shows ? `${s.rides.no_shows} did not come` : "completed"} to="/student/bookings" />
      </div>

      <div className="dash-grid">
        <ChartCard title="My hours per week" note="Scheduled and actual hours staff recorded for you. Check your own visa conditions." wide>
          <LineChart title="My hours per week" desc="Your scheduled, actual and wanted hours in each of the last weeks." labels={labels} series={hourSeries} format={hours} />
        </ChartCard>

        <ChartCard title="My applications">
          {applications === 0 ? <p className="muted">No applications yet. <Link to="/jobs">Find farm jobs</Link>.</p>
            : <BarList title="My applications by status" items={countBars(s.applications_by_status, APPLICATION_LABELS)} hideZero />}
        </ChartCard>

        <ChartCard title="My rides">
          <ul className="attention">
            <li><span className="count">{s.rides.upcoming}</span><span>accepted seats on upcoming rides</span></li>
            <li><span className="count">{s.rides.waiting}</span><span>requests waiting for a driver</span></li>
            <li><span className="count">{s.rides.completed}</span><span>rides taken</span></li>
            <li><span className="count">{s.rides.late_cancels}</span><span>late cancels</span></li>
            <li><span className="count">{s.rides.no_shows}</span><span>times you did not come</span></li>
          </ul>
          <p className="small" style={{ marginBottom: 0 }}><Link to="/rides">Find a ride</Link> · <Link to="/student/bookings">My rides</Link></p>
        </ChartCard>
      </div>

      {d && (
        <section className="grid" aria-labelledby="driving-heading">
          <h2 id="driving-heading" style={{ margin: "8px 0 0" }}>Driving</h2>
          {d.next_expiry && d.next_expiry.days <= 30 && (
            <p className={d.next_expiry.days < 0 ? "notice error" : "notice"}>{nextExpiryText(d.next_expiry)}. <Link to="/student/driving">Update it</Link>.</p>
          )}
          {!d.can_publish_trips && <p className="notice">You cannot offer rides right now ({DRIVER_LABELS[d.status]}). <Link to="/student/driving">See what is missing</Link>.</p>}
          <div className="tiles compact">
            <StatTile label="Upcoming trips" value={d.trips.upcoming} to="/student/trips" />
            <StatTile label="Trips done" value={d.trips.completed} note={d.trips.cancelled ? `${d.trips.cancelled} cancelled` : undefined} to="/student/trips" />
            <StatTile label="Passengers carried" value={d.passengers_carried} />
            <StatTile label="Seats filled" value={percentText(d.fill_rate_percent)} note={`${d.seats_filled_total} of ${d.seats_offered_total} seats, done trips`} />
            <StatTile label="Shares marked paid" value={moneyExact(d.shares_paid_total)} note={`${d.payments.paid} paid · ${d.payments.not_paid} not paid`} />
          </div>
          <p className="muted small" style={{ margin: 0 }}>Shares are a record only; FarmConnect does not handle money.</p>
          <ChartCard title="My trips per week" note="Completed trips, by the week they left.">
            <ColumnChart title="My trips per week" desc="Your completed trips in each of the last weeks." labels={labels}
              series={[{ name: "Trips", values: d.trips_per_week, slot: 1 }]} />
          </ChartCard>
          {d.next_expiry && d.next_expiry.days > 30 && <p className="muted small" style={{ margin: 0 }}>Next: {nextExpiryText(d.next_expiry)}.</p>}
        </section>
      )}
    </div>
  );
}
