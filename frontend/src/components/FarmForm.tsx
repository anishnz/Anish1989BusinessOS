import { useState, type FormEvent } from "react";

import { api, ApiError } from "../api";
import { FARM_CATEGORIES, FARM_STATUSES, fieldErrors } from "../farmconnect";
import type { Farm, Region } from "../types";
import { useData } from "./useData";

const FIELDS = ["name", "business_name", "nzbn", "category", "region", "address", "website", "contact_person", "contact_phone",
  "contact_email", "transport_notes", "accommodation_notes", "about", "status"] as const;
type Values = Record<(typeof FIELDS)[number], string>;

function start(farm?: Farm): Values {
  const v = {} as Values;
  for (const k of FIELDS) v[k] = farm ? String(farm[k] ?? "") : "";
  if (!farm) { v.category = "kiwifruit"; v.status = "draft"; }
  return v;
}

/** Add or change a farm (task F.3, staff with FarmConnect – Edit). Contact details stay with staff. */
export default function FarmForm({ farm, onSaved, readOnly }: { farm?: Farm; onSaved: (f: Farm) => void; readOnly?: boolean }) {
  const regions = useData<Region[]>("/api/farmconnect/regions/");
  const [v, setV] = useState<Values>(() => start(farm));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!v.name.trim()) return setProblem("Enter the farm name.");
    if (!v.region) return setProblem("Choose the region.");
    setBusy(true);
    setProblem("");
    setErrors({});
    try {
      const body = { ...v, region: Number(v.region) };
      const saved = await api<Farm>(farm ? `/api/farmconnect/staff/farms/${farm.id}/` : "/api/farmconnect/staff/farms/", { method: farm ? "PATCH" : "POST", body });
      onSaved(saved);
      if (!farm) setV(start());
    } catch (err) {
      setErrors(err instanceof ApiError ? fieldErrors(err.data) : {});
      setProblem(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const set = (k: keyof Values) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  const err = (k: string) => errors[k] && <p className="error small" style={{ margin: "4px 0 0" }}>{errors[k]}</p>;
  const text = (k: keyof Values, label: string, extra: Record<string, unknown> = {}) => (
    <div>
      <label htmlFor={`farm-${k}`}>{label}</label>
      <input id={`farm-${k}`} value={v[k]} onChange={set(k)} disabled={readOnly} style={{ width: "100%" }} {...extra} />
      {err(k)}
    </div>
  );
  const area = (k: keyof Values, label: string, max: number) => (
    <div>
      <label htmlFor={`farm-${k}`}>{label}</label>
      <textarea id={`farm-${k}`} rows={3} maxLength={max} value={v[k]} onChange={set(k)} disabled={readOnly} style={{ width: "100%" }} />
      {err(k)}
    </div>
  );

  // A region switched off later may be missing from the list; keep it selectable so saving does not change it.
  const regionList = regions.data ?? [];
  const missing = farm && !regionList.some((r) => r.id === farm.region) ? [{ id: farm.region, name: farm.region_name }] : [];

  return (
    <form onSubmit={save}>
      {problem && <p className="error" role="alert">{problem}</p>}
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0 12px" }}>
        {text("name", "Farm name", { required: true, maxLength: 120 })}
        {text("business_name", "Business name (optional)", { maxLength: 120 })}
        {text("nzbn", "NZBN (optional, 13 digits)", { inputMode: "numeric", maxLength: 13 })}
        <div>
          <label htmlFor="farm-category">Kind of farm</label>
          <select id="farm-category" value={v.category} onChange={set("category")} disabled={readOnly} style={{ width: "100%" }}>
            {FARM_CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
          </select>
          {err("category")}
        </div>
        <div>
          <label htmlFor="farm-region">Region</label>
          <select id="farm-region" value={v.region} onChange={set("region")} disabled={readOnly} required style={{ width: "100%" }}>
            <option value="">Choose…</option>
            {[...missing, ...regionList].map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
          {err("region")}
        </div>
        {text("address", "Address (optional)", { maxLength: 200 })}
        {text("website", "Website (optional)", { type: "url", placeholder: "https://" })}
        <div>
          <label htmlFor="farm-status">Status</label>
          <select id="farm-status" value={v.status} onChange={set("status")} disabled={readOnly} style={{ width: "100%" }}>
            {FARM_STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          {err("status")}
        </div>
      </div>
      <fieldset style={{ marginTop: 12 }}>
        <legend>Contact at the farm (staff only, never shown to students)</legend>
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0 12px" }}>
          {text("contact_person", "Contact person", { maxLength: 120 })}
          {text("contact_phone", "Phone", { type: "tel", maxLength: 30 })}
          {text("contact_email", "Email", { type: "email" })}
        </div>
      </fieldset>
      <p className="muted small">Shown to students:</p>
      {area("about", "About the farm (optional)", 1000)}
      {area("transport_notes", "Transport notes (optional)", 500)}
      {area("accommodation_notes", "Where to stay (optional)", 500)}
      {!readOnly && (
        <div className="row" style={{ marginTop: 10 }}>
          <button className="primary" type="submit" disabled={busy}>{farm ? "Save farm" : "Add farm"}</button>
        </div>
      )}
    </form>
  );
}
