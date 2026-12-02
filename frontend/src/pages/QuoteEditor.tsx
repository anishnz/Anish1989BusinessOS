import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api, ApiError, money, when } from "../api";
import { useAuth } from "../auth";
import { useData } from "../components/useData";
import { eventWhen } from "../enquiries";
import { extraLine, fromCents, lineTotal, move, packageLine, plainNumber, totals } from "../quotes";
import type { Package, Quote, QuoteLine } from "../types";

interface Draft {
  guests: string;
  valid_until: string;
  notes: string;
  terms: string;
  discount_kind: "" | "amount" | "percent";
  discount_value: string;
  discount_reason: string;
  lines: QuoteLine[];
}

function toDraft(q: Quote): Draft {
  return {
    guests: q.guests === null ? "" : String(q.guests), valid_until: q.valid_until, notes: q.notes, terms: q.terms,
    discount_kind: q.discount_kind, discount_value: q.discount_kind ? q.discount_value : "", discount_reason: q.discount_reason,
    lines: q.lines.map((l) => ({ ...l, quantity: plainNumber(l.quantity) })),
  };
}

/** One quote version (task 3.2). Drafts can be changed; a sent version is shown read-only. */
export default function QuoteEditor() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { can } = useAuth();
  const { data, setData, error } = useData<Quote>(`/api/events/quotes/${id}/`);
  const packages = useData<Package[]>("/api/events/packages/?offered=1");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [pick, setPick] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (data) {
      setDraft(toDraft(data));
      setDirty(false);
    }
  }, [data]);

  if (error) return <p className="error">{error}</p>;
  if (!data || !draft) return <p className="muted">Loading…</p>;

  const isDraft = data.status === "draft";
  const editable = isDraft && can("events.edit");
  const sums = totals(draft.lines, draft.discount_kind, draft.discount_value);

  function change(next: Partial<Draft>) {
    setDraft({ ...draft!, ...next });
    setDirty(true);
    setSaved("");
  }

  function changeLine(index: number, next: Partial<QuoteLine>) {
    change({ lines: draft!.lines.map((l, i) => (i === index ? { ...l, ...next } : l)) });
  }

  async function run(work: () => Promise<Quote>, done = "") {
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      const result = await work();
      if (String(result.id) !== id) navigate(`/quotes/${result.id}`);
      else setData(result);
      setSaved(done);
      return true;
    } catch (e) {
      setProblem(e instanceof ApiError && e.status === 409 ? "Someone else changed this quote. Reload the page to see their change." :
        e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  const save = () => run(() => api<Quote>(`/api/events/quotes/${id}/`, { method: "PUT", body: { ...draft, revision: data.revision } }), "Saved.");

  async function send() {
    if (dirty && !(await save())) return;
    await run(() => api<Quote>(`/api/events/quotes/${id}/send/`, { method: "POST" }), "Marked as sent. This version is now locked.");
  }

  async function removeDraft() {
    setBusy(true);
    try {
      await api(`/api/events/quotes/${id}/`, { method: "DELETE" });
      navigate(`/enquiries/${data!.enquiry}`);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      setBusy(false);
    }
  }

  function addPackage() {
    const p = packages.data?.find((x) => String(x.id) === pick);
    if (!p) return;
    change({ lines: [...draft!.lines, packageLine(p, draft!.guests ? Number(draft!.guests) : null)] });
    setPick("");
  }

  return (
    <div className="grid" style={{ maxWidth: 1100 }}>
      <p className="small"><Link to={`/enquiries/${data.enquiry}`}>← Enquiry #{data.enquiry}{data.enquiry_name ? ` · ${data.enquiry_name}` : ""}</Link></p>
      <div className="row">
        <h1 style={{ marginRight: "auto" }}>Quote {data.label}</h1>
        <span className={`pill${isDraft ? " needs" : ""}`}>{data.expired ? "Expired" : data.status_label}</span>
      </div>
      {data.sent_at && <p className="muted" style={{ margin: 0 }}>Sent {when(data.sent_at)}{data.sent_by_email ? ` by ${data.sent_by_email}` : ""}.</p>}
      {data.status === "cancelled" && <p className="notice" style={{ margin: 0 }}>Cancelled: {data.cancel_reason}</p>}
      {data.has_draft && <p className="notice" style={{ margin: 0 }}>There is a newer draft. <Link to={`/quotes/${data.has_draft}`}>Open it</Link></p>}
      {data.warnings.length > 0 && <div className="notice">{data.warnings.map((w) => <div key={w}>{w}</div>)}</div>}
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      <div className="card">
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0 14px" }}>
          <div>
            <label htmlFor="q-guests">Guests</label>
            <input id="q-guests" type="number" min={1} value={draft.guests} disabled={!editable} onChange={(e) => change({ guests: e.target.value })} style={{ width: "100%" }} />
          </div>
          <div>
            <label htmlFor="q-valid">Valid until</label>
            <input id="q-valid" type="date" value={draft.valid_until} disabled={!editable} onChange={(e) => change({ valid_until: e.target.value })} style={{ width: "100%" }} />
          </div>
          <div>
            <span className="muted small">Event date</span>
            <div style={{ paddingTop: 8 }}>{eventWhen(data.event_date, null)}</div>
          </div>
        </div>
      </div>

      <div className="card table-wrap">
        <table>
          <thead><tr><th style={{ width: "38%" }}>Item</th><th className="num">Quantity</th><th>Unit</th><th className="num">Price</th><th className="num">Total</th>{editable && <th></th>}</tr></thead>
          <tbody>
            {draft.lines.map((l, i) => (
              <tr key={i}>
                <td>
                  {editable ? (
                    <>
                      <input aria-label={`Line ${i + 1} name`} value={l.name} maxLength={100} onChange={(e) => changeLine(i, { name: e.target.value })} style={{ width: "100%" }} />
                      <textarea aria-label={`Line ${i + 1} description`} rows={l.kind === "package" ? 5 : 1} maxLength={3000} value={l.description}
                        placeholder="Description (optional)" onChange={(e) => changeLine(i, { description: e.target.value })} style={{ width: "100%", marginTop: 4 }} />
                    </>
                  ) : (
                    <><strong>{l.name}</strong>{l.description && <div className="muted small" style={{ whiteSpace: "pre-line" }}>{l.description}</div>}</>
                  )}
                  <div className="muted small">{l.kind === "package" ? "Package" : "Extra"}</div>
                </td>
                <td className="num">
                  {editable ? <input aria-label={`Line ${i + 1} quantity`} inputMode="decimal" value={l.quantity} onChange={(e) => changeLine(i, { quantity: e.target.value })} style={{ width: 80 }} /> : plainNumber(l.quantity)}
                </td>
                <td>
                  {editable && l.kind === "extra" ? (
                    <select aria-label={`Line ${i + 1} unit`} value={l.unit} onChange={(e) => changeLine(i, { unit: e.target.value as QuoteLine["unit"] })}>
                      <option value="each">each</option><option value="hour">per hour</option><option value="guest">per guest</option>
                    </select>
                  ) : ({ guest: "per guest", hour: "per hour", each: "each" }[l.unit])}
                </td>
                <td className="num">
                  {editable ? <input aria-label={`Line ${i + 1} price`} inputMode="decimal" value={l.unit_price} onChange={(e) => changeLine(i, { unit_price: e.target.value })} style={{ width: 90 }} /> : money(l.unit_price)}
                </td>
                <td className="num">{money(fromCents(lineTotal(l)))}</td>
                {editable && (
                  <td>
                    <div className="row" style={{ flexWrap: "nowrap" }}>
                    <button aria-label="Move up" disabled={i === 0} onClick={() => change({ lines: move(draft.lines, i, -1) })}>↑</button>
                    <button aria-label="Move down" disabled={i === draft.lines.length - 1} onClick={() => change({ lines: move(draft.lines, i, 1) })}>↓</button>
                    <button aria-label="Remove line" onClick={() => change({ lines: draft.lines.filter((_, n) => n !== i) })}>✕</button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
            {draft.lines.length === 0 && <tr><td colSpan={6} className="muted">No lines yet. Add a package or an extra.</td></tr>}
          </tbody>
        </table>
        {editable && (
          <div className="row" style={{ marginTop: 12 }}>
            <select aria-label="Package to add" value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Choose a package…</option>
              {packages.data?.map((p) => <option key={p.id} value={p.id}>{p.name} ({money(p.price_per_guest)} per guest)</option>)}
            </select>
            <button disabled={!pick} onClick={addPackage}>Add package</button>
            <button onClick={() => change({ lines: [...draft.lines, extraLine()] })}>+ Add extra</button>
            {packages.data && packages.data.length === 0 && <span className="muted small">No packages yet: set them up under Packages.</span>}
          </div>
        )}
      </div>

      <div className="two">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Discount</h2>
          <select aria-label="Discount" value={draft.discount_kind} disabled={!editable} onChange={(e) => change({ discount_kind: e.target.value as Draft["discount_kind"] })}>
            <option value="">No discount</option><option value="percent">Percentage</option><option value="amount">Amount (NZ$)</option>
          </select>
          {draft.discount_kind && (
            <div className="row" style={{ marginTop: 8 }}>
              <input aria-label="Discount value" inputMode="decimal" value={draft.discount_value} disabled={!editable} onChange={(e) => change({ discount_value: e.target.value })} style={{ width: 100 }} />
              <span>{draft.discount_kind === "percent" ? "%" : "NZ$"}</span>
              <input aria-label="Reason for the discount" placeholder="Reason, shown to the customer" maxLength={120} value={draft.discount_reason} disabled={!editable}
                onChange={(e) => change({ discount_reason: e.target.value })} style={{ flex: 1, minWidth: 180 }} />
            </div>
          )}
          <label htmlFor="q-notes">Message to the customer</label>
          <textarea id="q-notes" rows={3} maxLength={3000} value={draft.notes} disabled={!editable} onChange={(e) => change({ notes: e.target.value })} style={{ width: "100%" }} />
          <label htmlFor="q-terms">Terms</label>
          <textarea id="q-terms" rows={3} maxLength={3000} value={draft.terms} disabled={!editable} onChange={(e) => change({ terms: e.target.value })} style={{ width: "100%" }} />
        </div>
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Total</h2>
          <table>
            <tbody>
              <tr><td>Subtotal</td><td className="num">{money(fromCents(sums.subtotal))}</td></tr>
              {sums.discount > 0 && <tr><td>Discount{draft.discount_reason ? ` (${draft.discount_reason})` : ""}</td><td className="num">−{money(fromCents(sums.discount))}</td></tr>}
              <tr><td><strong>Total including GST</strong></td><td className="num"><strong>{money(fromCents(sums.total))}</strong></td></tr>
              <tr><td className="muted">GST included (15%)</td><td className="num muted">{money(fromCents(sums.gst))}</td></tr>
            </tbody>
          </table>
          {dirty && <p className="muted small">Not saved yet. The server works out the final total when you save.</p>}
          <div className="row" style={{ marginTop: 12 }}>
            {editable && <button className="primary" disabled={busy || !dirty} onClick={save}>Save draft</button>}
            {editable && <button disabled={busy || draft.lines.length === 0} onClick={send}>Mark as sent</button>}
            {isDraft && can("events.delete") && <button disabled={busy} onClick={removeDraft}>Delete draft</button>}
            {data.status === "sent" && can("events.edit") && !data.has_draft && (
              <button className="primary" disabled={busy} onClick={() => run(() => api<Quote>(`/api/events/quotes/${id}/new-version/`, { method: "POST" }))}>Change (new version)</button>
            )}
            {data.status === "sent" && can("events.edit") && !cancelling && <button disabled={busy} onClick={() => setCancelling(true)}>Cancel quote</button>}
          </div>
          {cancelling && (
            <div className="row" style={{ marginTop: 8 }}>
              <input aria-label="Why is it cancelled?" placeholder="Why is it cancelled?" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} style={{ flex: 1 }} />
              <button className="primary" disabled={busy || !reason.trim()}
                onClick={async () => { if (await run(() => api<Quote>(`/api/events/quotes/${id}/cancel/`, { method: "POST", body: { reason } }))) setCancelling(false); }}>Cancel quote</button>
              <button onClick={() => setCancelling(false)}>Keep it</button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
