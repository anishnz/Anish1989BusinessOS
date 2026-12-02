import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useData } from "../components/useData";
import { applicationTone, dateRangeText, dateText, jobSearchQuery, JOBS_NOTICE, PAY_NOTE, WORK_TYPES } from "../farmconnect";
import type { JobSearchPage, Region } from "../types";
import { EmptyState, OrchardHills, PageHero } from "../components/illustrations";

/** Farm job search for students (task F.3). Only open jobs of published farms are listed. */
export default function Jobs() {
  const [params, setParams] = useSearchParams();
  const filters = {
    q: params.get("q") ?? "",
    region: params.get("region") ?? "",
    work_type: params.get("work_type") ?? "",
    starts_after: params.get("starts_after") ?? "",
    starts_before: params.get("starts_before") ?? "",
    page: Number(params.get("page") ?? 1) || 1,
  };
  const [form, setForm] = useState(filters);
  const regions = useData<Region[]>("/api/farmconnect/regions/");
  const { data, error } = useData<JobSearchPage>(`/api/farmconnect/jobs/${jobSearchQuery(filters)}`);

  function go(next: typeof filters) {
    setParams(new URLSearchParams(jobSearchQuery(next).slice(1)));
  }

  function search(e: FormEvent) {
    e.preventDefault();
    go({ ...form, page: 1 });
  }

  function clear() {
    const empty = { q: "", region: "", work_type: "", starts_after: "", starts_before: "", page: 1 };
    setForm(empty);
    go(empty);
  }

  return (
    <div className="grid" style={{ maxWidth: 900 }}>
      <PageHero title="Farm jobs" art={<OrchardHills />}>
        <p>Kiwifruit, avocado, berry and packhouse work around the Bay of Plenty.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{JOBS_NOTICE}</p>

      <form className="card" onSubmit={search} aria-label="Search farm jobs">
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: "0 10px" }}>
          <div>
            <label htmlFor="j-q">Search</label>
            <input id="j-q" placeholder="Title, farm or place" value={form.q} onChange={(e) => setForm({ ...form, q: e.target.value })} style={{ width: "100%" }} />
          </div>
          <div>
            <label htmlFor="j-region">Region</label>
            <select id="j-region" value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })} style={{ width: "100%" }}>
              <option value="">Any region</option>
              {regions.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="j-type">Type of work</label>
            <select id="j-type" value={form.work_type} onChange={(e) => setForm({ ...form, work_type: e.target.value })} style={{ width: "100%" }}>
              <option value="">Any work</option>
              {WORK_TYPES.map((w) => <option key={w.value} value={w.value}>{w.label}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="j-after">Starts on or after</label>
            <input id="j-after" type="date" value={form.starts_after} onChange={(e) => setForm({ ...form, starts_after: e.target.value })} style={{ width: "100%" }} />
          </div>
          <div>
            <label htmlFor="j-before">Starts on or before</label>
            <input id="j-before" type="date" value={form.starts_before} onChange={(e) => setForm({ ...form, starts_before: e.target.value })} style={{ width: "100%" }} />
          </div>
        </div>
        <div className="row" style={{ marginTop: 10 }}>
          <button className="primary" type="submit">Search</button>
          <button type="button" onClick={clear}>Clear</button>
        </div>
      </form>

      {error && <p className="error" role="alert">{error}</p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && <p className="muted small" style={{ margin: 0 }} role="status">{data.count === 1 ? "1 job" : `${data.count} jobs`}</p>}
      {data && data.results.length === 0 && <EmptyState><p>No open jobs match. Try fewer filters.</p></EmptyState>}

      {data?.results.map((j) => (
        <div key={j.id} className="card">
          <div className="row">
            <h2 style={{ margin: 0, marginRight: "auto", fontSize: "1.15rem" }}><Link to={`/jobs/${j.id}`}>{j.title}</Link></h2>
            {j.verified_only && <span className="pill">Verified students only</span>}
            {j.my_application && <span className={`pill ${applicationTone(j.my_application.status)}`}>{j.my_application.status_label}</span>}
          </div>
          <p style={{ margin: "6px 0 0" }}>{j.farm_name} · {j.region_name}{j.location ? ` · ${j.location}` : ""}</p>
          <p className="small" style={{ margin: "4px 0 0" }}>
            {j.work_type_label} · {dateRangeText(j.start_date, j.end_date)} · {j.workers_required === 1 ? "1 worker" : `${j.workers_required} workers`}
          </p>
          {j.pay_text && <p className="small" style={{ margin: "4px 0 0" }}>Pay: {j.pay_text} <span className="muted">({PAY_NOTE})</span></p>}
          {j.application_deadline && <p className="muted small" style={{ margin: "4px 0 0" }}>Apply by {dateText(j.application_deadline)}</p>}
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
