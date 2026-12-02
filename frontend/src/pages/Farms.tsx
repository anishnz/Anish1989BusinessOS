import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import FarmForm from "../components/FarmForm";
import { useData } from "../components/useData";
import { listOf } from "../farmconnect";
import type { Farm } from "../types";

/** FarmConnect farms, kept by staff (task F.3). */
export default function Farms() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const { data, error } = useData<Farm[] | { results: Farm[] }>("/api/farmconnect/staff/farms/");
  const [adding, setAdding] = useState(false);
  const farms = listOf(data);
  return (
    <div className="grid">
      <div className="row">
        <h1 style={{ margin: 0, marginRight: "auto" }}>Farms</h1>
        <Link to="/farm-jobs" className="button">Farm jobs</Link>
        {can("farmconnect.edit") && !adding && <button className="primary" onClick={() => setAdding(true)}>Add farm</button>}
      </div>
      <p className="muted small" style={{ margin: 0 }}>Students only see published farms, and never the contact details.</p>
      {adding && (
        <div className="card">
          <div className="row"><h2 style={{ margin: 0, marginRight: "auto" }}>New farm</h2><button onClick={() => setAdding(false)}>Cancel</button></div>
          <FarmForm onSaved={(f) => navigate(`/farms/${f.id}`)} />
        </div>
      )}
      {error && <p className="error">{error}</p>}
      <div className="card table-wrap">
        <table>
          <thead><tr><th>Farm</th><th>Kind</th><th>Region</th><th className="num">Open jobs</th><th className="num">All jobs</th><th>Status</th></tr></thead>
          <tbody>
            {farms.map((f) => (
              <tr key={f.id} className="link" onClick={() => navigate(`/farms/${f.id}`)}>
                <td><Link to={`/farms/${f.id}`} onClick={(e) => e.stopPropagation()}>{f.name}</Link>
                  {f.business_name && <div className="muted small">{f.business_name}</div>}</td>
                <td>{f.category_label}</td>
                <td>{f.region_name}</td>
                <td className="num">{f.open_job_count}</td>
                <td className="num">{f.job_count}</td>
                <td><span className={`pill ${f.status === "published" ? "ok" : ""}`}>{f.status === "published" ? "Published" : f.status === "draft" ? "Draft" : "Archived"}</span></td>
              </tr>
            ))}
            {data && farms.length === 0 && <tr><td colSpan={6} className="muted">No farms yet.</td></tr>}
            {!data && !error && <tr><td colSpan={6} className="muted">Loading…</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
