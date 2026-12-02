import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api";
import { useData } from "../components/useData";
import {
  bookingTone, isLateCancel, money, nzDateTime, passengerActions, PAYMENT_LABELS, PAYMENT_METHODS, RIDES_NOTICE, shareText,
} from "../farmconnect";
import type { Booking, PaymentMethod } from "../types";
import { CarOnRoad, EmptyState, PageHero } from "../components/illustrations";

const WHO: Record<string, string> = { passenger: "you", driver: "the driver", staff: "the FarmConnect team", system: "FarmConnect (the ride left)" };

/** A student's seat bookings: status, contact, cancel and payment marks (task F.5). */
export default function MyRides() {
  const { data, error, reload } = useData<Booking[]>("/api/farmconnect/me/bookings/");
  const [cancelling, setCancelling] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [method, setMethod] = useState<Record<string, PaymentMethod>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");

  async function run(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      await work();
      setSaved(done);
      await reload();
      return true;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function cancel(b: Booking) {
    const ok = await run(() => api(`/api/farmconnect/me/bookings/${b.id}/cancel/`, { method: "POST", body: { reason: reason.trim() } }), "Your booking is cancelled. We told the driver.");
    if (ok) {
      setCancelling(null);
      setReason("");
    }
  }

  function pay(b: Booking, status: "paid" | "not_paid") {
    const body = status === "paid" ? { status, method: method[b.id] || "cash" } : { status };
    return run(() => api(`/api/farmconnect/me/bookings/${b.id}/payment/`, { method: "POST", body }), status === "paid" ? "Marked as paid." : "Marked as not paid.");
  }

  return (
    <div className="grid" style={{ maxWidth: 900 }}>
      <p className="small"><Link to="/student">← My account</Link></p>
      <PageHero title="My rides" tone="sky" art={<CarOnRoad />}>
        <p>Seats you asked for, and their status.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{RIDES_NOTICE}</p>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && data.length === 0 && <EmptyState><p>You have not asked for a seat yet. <Link to="/rides">Find a ride</Link></p></EmptyState>}

      {data?.map((b) => {
        const actions = passengerActions(b);
        const late = isLateCancel(b.status, b.trip.departs_at);
        return (
          <div key={b.id} className="card grid" style={{ gap: 6 }}>
            <div className="row">
              <h2 style={{ margin: 0, marginRight: "auto", fontSize: "1.1rem" }}>
                <Link to={`/rides/${b.trip.id}`}>{b.trip.origin_name} → {b.trip.destination_name}</Link>
              </h2>
              <span className={`pill ${bookingTone(b.status)}`}>{b.status_label}</span>
            </div>
            <p style={{ margin: 0 }}>Leaves {nzDateTime(b.trip.departs_at)}{b.trip.status === "cancelled" ? " · the ride was cancelled" : ""}</p>
            <p className="small" style={{ margin: 0 }}>Pick-up: {b.trip.pickup} · Drop-off: {b.trip.dropoff}</p>
            <p className="small" style={{ margin: 0 }}>
              {b.seats === 1 ? "1 seat" : `${b.seats} seats`} · Driver {b.driver.first_name}{b.driver.public_username ? ` (${b.driver.public_username})` : ""}
            </p>
            <p className="small" style={{ margin: 0 }}>
              {b.share_per_seat ? <>Cost: {shareText(b.share_per_seat, b.seats)}{b.total ? ` · total ${money(b.total)}` : ""} · </> : null}
              <strong>{PAYMENT_LABELS[b.payment_status]}</strong>{b.payment_status === "paid" && b.payment_method ? ` (${PAYMENT_METHODS.find((m) => m.value === b.payment_method)?.label ?? b.payment_method})` : ""}
            </p>
            {b.contact && <p style={{ margin: 0 }}>Driver's mobile: <a href={`tel:${b.contact.replace(/\s/g, "")}`}>{b.contact}</a></p>}
            {b.reject_reason && <p className="small" style={{ margin: 0 }}>Driver's note: {b.reject_reason}</p>}
            {b.status === "cancelled" && (
              <p className="small" style={{ margin: 0 }}>
                Cancelled by {WHO[b.cancelled_by] ?? "someone"}{b.late_cancel ? " (late, within 12 hours of leaving)" : ""}{b.cancel_reason ? `: ${b.cancel_reason}` : ""}
              </p>
            )}

            {actions.includes("payment") && (
              <div className="row" style={{ gap: 6 }}>
                {b.payment_status === "not_paid" ? (
                  <>
                    <label className="sr-only" htmlFor={`m-${b.id}`}>How you paid</label>
                    <select id={`m-${b.id}`} value={method[b.id] || "cash"} onChange={(e) => setMethod({ ...method, [b.id]: e.target.value as PaymentMethod })}>
                      {PAYMENT_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                    </select>
                    <button className="small" disabled={busy} onClick={() => pay(b, "paid")}>Mark as paid</button>
                  </>
                ) : (
                  <button className="small" disabled={busy} onClick={() => pay(b, "not_paid")}>Mark as not paid</button>
                )}
              </div>
            )}

            {actions.includes("cancel") && (cancelling === b.id ? (
              <div className="grid" style={{ gap: 6 }}>
                {late && <p className="error" style={{ margin: 0 }}>The ride leaves within 12 hours. This will be shown as a late cancel. Please also message the driver.</p>}
                <label htmlFor={`c-${b.id}`}>Why are you cancelling? (the driver sees this)</label>
                <input id={`c-${b.id}`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
                <div className="row" style={{ gap: 6 }}>
                  <button className="small" disabled={busy || reason.trim().length < 3} onClick={() => cancel(b)}>Yes, cancel my booking</button>
                  <button className="small" onClick={() => { setCancelling(null); setReason(""); }}>No</button>
                </div>
              </div>
            ) : (
              <div><button className="small" disabled={busy} onClick={() => { setCancelling(b.id); setReason(""); }}>Cancel booking</button></div>
            ))}
          </div>
        );
      })}
    </div>
  );
}
