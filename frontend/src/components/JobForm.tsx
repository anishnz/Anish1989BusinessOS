import { useState, type FormEvent } from "react";

import { api, ApiError } from "../api";
import { fieldErrors, jobProblem, listOf, PAY_NOTE, WORK_TYPES } from "../farmconnect";
import type { Farm, StaffJob } from "../types";
import { useData } from "./useData";

const TEXT = ["farm", "title", "description", "work_type", "location", "workers_required", "pay_text", "start_date", "end_date",
  "working_days", "working_hours", "requirements", "transport_text", "accommodation_text", "application_deadline"] as const;
type Values = Record<(typeof TEXT)[number], string> & { verified_only: boolean };

function start(job?: StaffJob, farm?: string): Values {
  const v = { verified_only: job ? job.verified_only : true } as Values;
  for (const k of TEXT) v[k] = job ? String(job[k] ?? "") : "";
  if (!job) { v.work_type = "picking"; v.workers_required = "1"; v.farm = farm ?? ""; }
  return v;
}

/** Add or change a farm job (task F.3, FarmConnect – Edit). Saving a published job makes a new version. */
export default function JobForm({ job, farm, onSaved, readOnly }: { job?: StaffJob; farm?: string; onSaved: (j: StaffJob) => void; readOnly?: boolean }) {
  const farms = useData<Farm[] | { results: Farm[] }>("/api/farmconnect/staff/farms/");
  const [v, setV] = useState<Values>(() => start(job, farm));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    const issue = jobProblem(v);
    if (issue) return setProblem(issue);
    setBusy(true);
    setProblem("");
    setErrors({});
    try {
      const body = { ...v, workers_required: Number(v.workers_required), application_deadline: v.application_deadline || null };
      const saved = await api<StaffJob>(job ? `/api/farmconnect/staff/jobs/${job.id}/` : "/api/farmconnect/staff/jobs/", { method: job ? "PATCH" : "POST", body });
      onSaved(saved);
    } catch (err) {
      setErrors(err instanceof ApiError ? fieldErrors(err.data) : {});
      setProblem(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const set = (k: (typeof TEXT)[number]) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  const err = (k: string) => errors[k] && <p className="error small" style={{ margin: "4px 0 0" }}>{errors[k]}</p>;
  const input = (k: (typeof TEXT)[number], label: string, extra: Record<string, unknown> = {}) => (
    <div>
      <label htmlFor={`job-${k}`}>{label}</label>
      <input id={`job-${k}`} value={v[k]} onChange={set(k)} disabled={readOnly} style={{ width: "100%" }} {...extra} />
      {err(k)}
    </div>
  );
  const area = (k: (typeof TEXT)[number], label: string, max: number, rows = 3) => (
    <div>
      <label htmlFor={`job-${k}`}>{label}</label>
      <textarea id={`job-${k}`} rows={rows} maxLength={max} value={v[k]} onChange={set(k)} disabled={readOnly} style={{ width: "100%" }} />
      {err(k)}
    </div>
  );

  return (
    <form onSubmit={save}>
      {problem && <p className="error" role="alert">{problem}</p>}
      {job?.status === "published" && !readOnly && <p className="muted small">This job is published. Saving a change students can see makes a new version (now version {job.version}).</p>}
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0 12px" }}>
        <div>
          <label htmlFor="job-farm">Farm</label>
          <select id="job-farm" value={v.farm} onChange={set("farm")} disabled={readOnly || !!job} required style={{ width: "100%" }}>
            <option value="">Choose…</option>
            {listOf(farms.data).filter((f) => f.status !== "archived" || f.id === v.farm).map((f) => <option key={f.id} value={f.id}>{f.name}{f.status === "draft" ? " (draft)" : ""}</option>)}
          </select>
          {err("farm")}
        </div>
        {input("title", "Title", { required: true, maxLength: 120 })}
        <div>
          <label htmlFor="job-work_type">Type of work</label>
          <select id="job-work_type" value={v.work_type} onChange={set("work_type")} disabled={readOnly} style={{ width: "100%" }}>
            {WORK_TYPES.map((w) => <option key={w.value} value={w.value}>{w.label}</option>)}
          </select>
          {err("work_type")}
        </div>
        {input("location", "Where (optional)", { maxLength: 120, placeholder: "For example: Te Puke packhouse" })}
        {input("workers_required", "Workers needed", { type: "number", min: 1, max: 500, step: 1, required: true })}
        {input("pay_text", "Pay as the farm told us (optional)", { maxLength: 120, placeholder: "For example: NZ$23.50 an hour" })}
        {input("start_date", "Start date", { type: "date", required: true })}
        {input("end_date", "End date", { type: "date", required: true })}
        {input("application_deadline", "Apply by (optional)", { type: "date" })}
        {input("working_days", "Days (optional)", { maxLength: 120, placeholder: "For example: Monday to Friday" })}
        {input("working_hours", "Hours (optional)", { maxLength: 120, placeholder: "For example: 7:30 am to 4 pm" })}
      </div>
      <p className="muted small">Students see the pay with the words “{PAY_NOTE}”</p>
      <label className="row" style={{ gap: 8, margin: "8px 0" }}>
        <input type="checkbox" checked={v.verified_only} disabled={readOnly} onChange={(e) => setV({ ...v, verified_only: e.target.checked })} />
        Verified students only (untick to let students who are still being checked apply)
      </label>
      {err("verified_only")}
      {area("description", "Description", 3000, 5)}
      {area("requirements", "What students need (optional)", 1000)}
      {area("transport_text", "Transport (optional)", 500)}
      {area("accommodation_text", "Where to stay (optional)", 500)}
      {!readOnly && (
        <div className="row" style={{ marginTop: 10 }}>
          <button className="primary" type="submit" disabled={busy}>{job ? "Save job" : "Add job (as a draft)"}</button>
        </div>
      )}
    </form>
  );
}
