import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api";
import type { College } from "../types";
import { OrchardHills } from "../components/illustrations";

interface SignUpInfo {
  open: boolean;
  welcome_text: string;
}

const EMPTY = { email: "", password: "", first_name: "", last_name: "", nz_mobile: "", whatsapp: "", telegram: "", college: "", course: "", website: "" };

/** FarmConnect sign-up (task F.1). Public page: no login needed. */
export default function Join() {
  const [info, setInfo] = useState<SignUpInfo | null>(null);
  const [colleges, setColleges] = useState<College[]>([]);
  const [form, setForm] = useState(EMPTY);
  const [nepali, setNepali] = useState(false);
  const [terms, setTerms] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    api<SignUpInfo>("/api/farmconnect/sign-up/").then(setInfo).catch(() => setMissing(true));
    api<College[]>("/api/farmconnect/colleges/").then(setColleges).catch(() => undefined);
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    setProblem("");
    try {
      const r = await api<{ detail: string }>("/api/farmconnect/sign-up/", {
        method: "POST", body: { ...form, college: form.college || null, declared_nepali_student: nepali, accept_terms: terms },
      });
      setDone(r.detail);
    } catch (err) {
      if (err instanceof ApiError && err.data && typeof err.data === "object" && "fields" in err.data) {
        setErrors((err.data as { fields: Record<string, string> }).fields);
        setProblem("Please check the fields marked below.");
      } else {
        setProblem(err instanceof Error ? err.message : "Could not reach the server. Check your connection.");
      }
    } finally {
      setBusy(false);
    }
  }

  if (missing) return <div className="center"><div className="card login"><h1>Not available</h1><p className="muted">Student sign-up is not offered here.</p></div></div>;
  if (!info) return <p className="center muted">Loading…</p>;
  if (done) {
    return (
      <div className="center">
        <div className="card login" role="status">
          <div className="fc-banner"><OrchardHills /></div>
          <h1>Check your email</h1>
          <p>{done} The link works for 48 hours. Look in your spam folder too.</p>
          <p className="small"><Link to="/login">Go to log in</Link></p>
        </div>
      </div>
    );
  }

  const set = (key: keyof typeof EMPTY) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  const field = (key: keyof typeof EMPTY, label: string, props: Record<string, unknown> = {}) => (
    <div>
      <label htmlFor={`j-${key}`}>{label}</label>
      <input id={`j-${key}`} value={form[key]} onChange={set(key)} aria-invalid={!!errors[key]} style={{ width: "100%" }} {...props} />
      {errors[key] && <p className="error small" style={{ margin: "4px 0 0" }}>{errors[key]}</p>}
    </div>
  );

  return (
    <div className="center" style={{ alignItems: "flex-start", padding: "24px 16px" }}>
      <form className="card" onSubmit={submit} style={{ maxWidth: 560, width: "100%" }} noValidate>
        <div className="fc-banner"><OrchardHills /></div>
        <h1>Join Nepal Student FarmConnect NZ</h1>
        <p className="muted">{info.welcome_text}</p>
        {!info.open ? <p className="notice">Sign-up is closed at the moment.</p> : (
          <>
            {problem && <p className="error" role="alert">{problem}</p>}
            <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0 14px" }}>
              {field("first_name", "First name *", { autoComplete: "given-name", maxLength: 60 })}
              {field("last_name", "Last name *", { autoComplete: "family-name", maxLength: 60 })}
              {field("email", "Email *", { type: "email", autoComplete: "email" })}
              {field("password", "Password *", { type: "password", autoComplete: "new-password" })}
              {field("nz_mobile", "NZ mobile *", { type: "tel", placeholder: "021 123 4567", autoComplete: "tel" })}
              {field("whatsapp", "WhatsApp (optional)", { type: "tel", placeholder: "+977 98…" })}
              {field("telegram", "Telegram username (optional)", { maxLength: 40 })}
              <div>
                <label htmlFor="j-college">College (optional)</label>
                <select id="j-college" value={form.college} onChange={set("college")} style={{ width: "100%" }}>
                  <option value="">Choose…</option>
                  {colleges.map((c) => <option key={c.id} value={c.id}>{c.name}{c.city ? ` (${c.city})` : ""}</option>)}
                </select>
                {errors.college && <p className="error small">{errors.college}</p>}
              </div>
            </div>
            {field("course", "Course (optional)", { maxLength: 150 })}
            <div aria-hidden="true" style={{ position: "absolute", left: -10000, width: 1, height: 1, overflow: "hidden" }}>
              <label htmlFor="j-website">Leave this empty</label>
              <input id="j-website" tabIndex={-1} autoComplete="off" value={form.website} onChange={set("website")} />
            </div>
            <p className="small muted">Your phone numbers and email are never public. Only a random username (like student-7k3qa) and the verified badge are shown to others.</p>
            <label style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: 10, alignItems: "start", fontWeight: 500 }}>
              <input type="checkbox" checked={nepali} onChange={(e) => setNepali(e.target.checked)} style={{ marginTop: 4 }} />
              I am a Nepali student studying in New Zealand.
            </label>
            {errors.declared_nepali_student && <p className="error small">{errors.declared_nepali_student}</p>}
            <label style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: 10, alignItems: "start", fontWeight: 500 }}>
              <input type="checkbox" checked={terms} onChange={(e) => setTerms(e.target.checked)} style={{ marginTop: 4 }} />
              I accept the community rules and the privacy notice. I understand the platform does not promise jobs, hours, income or visa outcomes, and I will check my own visa conditions.
            </label>
            {errors.accept_terms && <p className="error small">{errors.accept_terms}</p>}
            <p><button className="primary" type="submit" disabled={busy}>{busy ? "Signing up…" : "Sign up"}</button></p>
          </>
        )}
        <p className="small">Already signed up? <Link to="/login">Log in</Link></p>
      </form>
    </div>
  );
}
