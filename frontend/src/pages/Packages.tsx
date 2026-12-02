import { useState, type FormEvent } from "react";

import { api, money } from "../api";
import { useAuth } from "../auth";
import { useData } from "../components/useData";
import type { Package } from "../types";

interface QuoteSettings {
  valid_days: number;
  terms: string;
}

const EMPTY = { name: "", description: "", items: "", price_per_guest: "", min_guests: "1" };
type PackageForm = typeof EMPTY;

/** Per-guest packages and quote settings (task 3.2). Changing them needs Catering and events – Configure. */
export default function Packages() {
  const { can } = useAuth();
  const editable = can("events.configure");
  const { data, reload, error } = useData<Package[]>("/api/events/packages/");
  const settings = useData<QuoteSettings>("/api/events/quote-settings/");
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [form, setForm] = useState<PackageForm>(EMPTY);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState("");

  function start(p: Package | null) {
    setProblem("");
    setEditing(p ? p.id : "new");
    setForm(p ? { name: p.name, description: p.description, items: p.items, price_per_guest: p.price_per_guest, min_guests: String(p.min_guests) } : EMPTY);
  }

  async function run(work: () => Promise<unknown>, done = "") {
    setBusy(true);
    setProblem("");
    setSaved("");
    try {
      await work();
      setSaved(done);
      return true;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function savePackage(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() => editing === "new"
      ? api("/api/events/packages/", { method: "POST", body: form })
      : api(`/api/events/packages/${editing}/`, { method: "PATCH", body: form }), "Package saved.");
    if (ok) {
      setEditing(null);
      reload();
    }
  }

  async function toggle(p: Package) {
    if (await run(() => api(`/api/events/packages/${p.id}/`, { method: "PATCH", body: { is_active: !p.is_active } }))) reload();
  }

  async function remove(p: Package) {
    if (await run(() => api(`/api/events/packages/${p.id}/`, { method: "DELETE" }), "Package deleted.")) reload();
  }

  async function saveSettings(e: FormEvent) {
    e.preventDefault();
    if (!settings.data) return;
    await run(async () => settings.setData(await api<QuoteSettings>("/api/events/quote-settings/", { method: "PUT", body: settings.data })), "Settings saved.");
  }

  const set = (key: keyof PackageForm) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });

  return (
    <div className="grid" style={{ maxWidth: 980 }}>
      <div className="row">
        <h1 style={{ marginRight: "auto" }}>Packages</h1>
        {editable && editing === null && <button className="primary" onClick={() => start(null)}>+ New package</button>}
      </div>
      <p className="muted" style={{ margin: 0 }}>Per-guest packages for quotes. Prices are in NZ$ and include GST. Changing a package never changes a quote that was already made.</p>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}
      {error && <p className="error">{error}</p>}

      {editing !== null && (
        <form className="card" onSubmit={savePackage}>
          <h2 style={{ marginTop: 0 }}>{editing === "new" ? "New package" : "Change package"}</h2>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0 14px" }}>
            <div><label htmlFor="p-name">Name</label><input id="p-name" value={form.name} maxLength={100} onChange={set("name")} style={{ width: "100%" }} /></div>
            <div><label htmlFor="p-price">Price per guest (NZ$)</label><input id="p-price" inputMode="decimal" value={form.price_per_guest} onChange={set("price_per_guest")} style={{ width: "100%" }} /></div>
            <div><label htmlFor="p-min">Minimum guests</label><input id="p-min" type="number" min={1} value={form.min_guests} onChange={set("min_guests")} style={{ width: "100%" }} /></div>
          </div>
          <label htmlFor="p-desc">Description for the customer</label>
          <textarea id="p-desc" rows={2} maxLength={1000} value={form.description} onChange={set("description")} style={{ width: "100%" }} />
          <label htmlFor="p-items">What is included (one item per line)</label>
          <textarea id="p-items" rows={5} maxLength={3000} value={form.items} onChange={set("items")} style={{ width: "100%" }} />
          <div className="row" style={{ marginTop: 12 }}>
            <button className="primary" type="submit" disabled={busy}>Save package</button>
            <button type="button" onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </form>
      )}

      <div className="card table-wrap">
        <table>
          <thead><tr><th>Package</th><th className="num">Per guest</th><th className="num">Minimum</th><th>Offered</th>{editable && <th></th>}</tr></thead>
          <tbody>
            {data?.map((p) => (
              <tr key={p.id}>
                <td><strong>{p.name}</strong>{p.description && <div className="muted small">{p.description}</div>}
                  {p.items && <div className="small">{p.items.split("\n").join(" · ")}</div>}</td>
                <td className="num">{money(p.price_per_guest)}</td>
                <td className="num">{p.min_guests}</td>
                <td>{p.is_active ? "Yes" : <span className="muted">No</span>}</td>
                {editable && (
                  <td>
                    <div className="row" style={{ justifyContent: "flex-end" }}>
                      <button onClick={() => start(p)} disabled={busy}>Change</button>
                      <button onClick={() => toggle(p)} disabled={busy}>{p.is_active ? "Switch off" : "Switch on"}</button>
                      <button onClick={() => remove(p)} disabled={busy}>Delete</button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
            {data && data.length === 0 && <tr><td colSpan={5} className="muted">No packages yet.</td></tr>}
          </tbody>
        </table>
      </div>

      {settings.data && (
        <form className="card" onSubmit={saveSettings}>
          <h2 style={{ marginTop: 0 }}>Quote settings</h2>
          <label htmlFor="s-days">New quotes are valid for (days)</label>
          <input id="s-days" type="number" min={1} max={365} value={settings.data.valid_days} disabled={!editable}
            onChange={(e) => settings.setData({ ...settings.data!, valid_days: Number(e.target.value) })} />
          <label htmlFor="s-terms">Terms on every new quote</label>
          <textarea id="s-terms" rows={4} maxLength={3000} value={settings.data.terms} disabled={!editable} style={{ width: "100%" }}
            onChange={(e) => settings.setData({ ...settings.data!, terms: e.target.value })} />
          {editable && <p><button className="primary" type="submit" disabled={busy}>Save settings</button></p>}
        </form>
      )}
    </div>
  );
}
