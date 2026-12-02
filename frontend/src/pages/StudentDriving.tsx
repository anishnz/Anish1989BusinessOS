import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api, ApiError, when } from "../api";
import {
  canChangeDriving, canUploadLicence, DRIVER_NOTICE, driverTone, expiryLevel, expiryText, fieldErrors, fileProblem,
  FULL_LICENCE_TEXT, licenceProblem, normaliseLicence, normalisePlate, today, vehicleName, vehicleProblem, vehicleTone,
  type VehicleForm,
} from "../farmconnect";
import type { DriverMe, StudentProfile, VehicleMe } from "../types";
import { CarOnRoad, PageHero } from "../components/illustrations";

const EMPTY_CAR: VehicleForm = {
  make: "", model: "", year: "", colour: "", registration: "", passenger_seats: "", rego_expires: "", wof_expires: "", insured: false,
};

function carForm(v: VehicleMe): VehicleForm {
  return {
    make: v.make, model: v.model, year: String(v.year), colour: v.colour, registration: v.registration,
    passenger_seats: String(v.passenger_seats), rego_expires: v.rego_expires, wof_expires: v.wof_expires, insured: v.insured,
  };
}

function Expiry({ date, label }: { date: string | null; label: string }) {
  const day = today();
  const level = expiryLevel(date, day);
  return (
    <span className={level === "expired" ? "error" : level === "soon" ? "warning-text" : ""}>
      {label}: {expiryText(date, day)}
    </span>
  );
}

/** A verified student becomes a driver: licence, licence photo and cars (task F.4). */
export default function StudentDriving() {
  const [me, setMe] = useState<StudentProfile | null>(null);
  const [driver, setDriver] = useState<DriverMe | null | undefined>(undefined);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [licence, setLicence] = useState("");
  const [car, setCar] = useState<VehicleForm | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [retiring, setRetiring] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const profile = await api<StudentProfile>("/api/farmconnect/me/");
      setMe(profile);
      try {
        const d = await api<DriverMe>("/api/farmconnect/me/driver/");
        setDriver(d);
        setConfirmed(d.full_licence_confirmed);
        setLicence(d.licence_number);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) setDriver(null);
        else throw e;
      }
      setLoadError("");
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : "Something went wrong.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function run(action: () => Promise<DriverMe | unknown>, message: string): Promise<boolean> {
    setBusy(true);
    setProblem("");
    setErrors({});
    setSaved("");
    try {
      await action();
      setSaved(message);
      await load();
      return true;
    } catch (e) {
      if (e instanceof ApiError) setErrors(fieldErrors(e.data));
      setProblem(e instanceof Error ? e.message : "Something went wrong.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function saveLicence(e: FormEvent) {
    e.preventDefault();
    if (!confirmed) return setProblem("Tick that you hold a full New Zealand car licence.");
    const issue = licenceProblem(licence);
    if (issue) return setProblem(issue);
    const first = !driver;
    await run(() => api<DriverMe>("/api/farmconnect/me/driver/", {
      method: "POST", body: { full_licence_confirmed: true, licence_number: normaliseLicence(licence) },
    }), first ? "Saved. Now upload a photo of the front of your licence." : "Saved.");
  }

  async function uploadLicence() {
    const file = fileInput.current?.files?.[0];
    if (!file) return setProblem("Choose a photo or scan of your licence.");
    const issue = fileProblem(file);
    if (issue) return setProblem(issue);
    const body = new FormData();
    body.append("file", file);
    if (await run(() => api<DriverMe>("/api/farmconnect/me/driver/licence/", { method: "POST", body }), "Uploaded. We will email you when it is checked.")) {
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function saveCar(e: FormEvent) {
    e.preventDefault();
    if (!car) return;
    const issue = vehicleProblem(car, today(), new Date().getFullYear());
    if (issue) return setProblem(issue);
    const body = {
      make: car.make.trim(), model: car.model.trim(), year: Number(car.year), colour: car.colour.trim(),
      registration: normalisePlate(car.registration), passenger_seats: Number(car.passenger_seats),
      rego_expires: car.rego_expires, wof_expires: car.wof_expires, insured: car.insured,
    };
    const ok = await run(() => editing
      ? api(`/api/farmconnect/me/vehicles/${editing}/`, { method: "PATCH", body })
      : api("/api/farmconnect/me/vehicles/", { method: "POST", body }), "Saved. The car will be checked again before you can use it for trips.");
    if (ok) {
      setCar(null);
      setEditing(null);
    }
  }

  async function retire(v: VehicleMe) {
    if (await run(() => api(`/api/farmconnect/me/vehicles/${v.id}/retire/`, { method: "POST" }), `${vehicleName(v)} is no longer used.`)) setRetiring(null);
  }

  const setField = (key: keyof VehicleForm, value: string | boolean) => setCar((c) => (c ? { ...c, [key]: value } : c));

  if (loadError) return <p className="error">{loadError}</p>;
  if (!me || driver === undefined) return <p className="muted">Loading…</p>;

  const activeCars = driver?.vehicles.filter((v) => v.status !== "retired") ?? [];
  const changeable = !driver || canChangeDriving(driver.status);

  return (
    <div className="grid" style={{ maxWidth: 900 }}>
      <p className="small"><Link to="/student">← My account</Link></p>
      <PageHero title="Driving" tone="sky" art={<CarOnRoad />}>
        <p>Offer rides to other students once your licence and car are checked.</p>
      </PageHero>
      <p className="notice" style={{ margin: 0 }}>{DRIVER_NOTICE}</p>
      {problem && <p className="error" role="alert">{problem}</p>}
      {saved && <p className="muted" role="status">{saved}</p>}

      {me.status !== "approved" && !driver && (
        <div className="card"><p style={{ margin: 0 }}>Your account must be verified first. Then you can offer rides as a driver.</p></div>
      )}

      {driver && (
        <div className="card">
          <div className="row" style={{ alignItems: "center" }}>
            <h2 style={{ margin: 0, marginRight: "auto" }}>Your driver status</h2>
            <span className={`pill ${driverTone(driver.status)}`}>{driver.status_label}</span>
          </div>
          {driver.reason && <p><strong>Reason:</strong> {driver.reason}</p>}
          <p><Expiry date={driver.licence_expires} label="Licence" /></p>
          {driver.can_publish_trips ? (
            <p className="muted" style={{ marginBottom: 0 }}>You can offer rides. <Link to="/student/trips">Go to My trips</Link></p>
          ) : (
            <>
              <p style={{ marginBottom: 4 }}>Before you can offer rides:</p>
              <ul style={{ marginTop: 0 }}>{driver.why_not.map((w) => <li key={w}>{w}</li>)}</ul>
            </>
          )}
        </div>
      )}

      {(me.status === "approved" || driver) && changeable && (
        <form className="card grid" onSubmit={saveLicence} noValidate>
          <h2 style={{ margin: 0 }}>{driver ? "Your licence" : "Become a driver"}</h2>
          <label className="row" style={{ gap: 8, alignItems: "flex-start" }}>
            <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
            <span>{FULL_LICENCE_TEXT}. Learner and restricted licences cannot carry passengers.</span>
          </label>
          <label>
            Licence number
            <input value={licence} onChange={(e) => setLicence(e.target.value)} placeholder="For example AB123456" maxLength={12}
              autoComplete="off" aria-invalid={!!errors.licence_number} />
          </label>
          {errors.licence_number && <p className="error">{errors.licence_number}</p>}
          <p className="small muted" style={{ margin: 0 }}>
            Only you and the FarmConnect team can see your licence number.
            {driver?.status === "approved" && " Changing it means your licence is checked again."}
          </p>
          <div><button className="primary" disabled={busy}>{driver ? "Save licence details" : "Become a driver"}</button></div>
        </form>
      )}

      {driver && (
        <div className="card grid">
          <h2 style={{ margin: 0 }}>Licence photo</h2>
          {driver.licence_document ? (
            <p style={{ margin: 0 }}>
              Sent {when(driver.licence_document.uploaded_at)}. Status: <strong>{driver.licence_document.status.replace("_", " ")}</strong>
              {driver.licence_document.reason && <> · {driver.licence_document.reason}</>}
            </p>
          ) : (
            <p style={{ margin: 0 }}>Upload a clear photo or scan of the <strong>front</strong> of your licence (PDF, JPG or PNG, up to 5 MB).</p>
          )}
          {canUploadLicence(driver.status, driver.licence_document) ? (
            <div className="row">
              <label className="sr-only" htmlFor="licence-file">Licence photo</label>
              <input id="licence-file" type="file" ref={fileInput} accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" />
              <button disabled={busy} onClick={uploadLicence}>{driver.licence_document ? "Upload a new photo" : "Upload"}</button>
            </div>
          ) : (
            driver.licence_document?.status === "under_review" && <p className="muted small" style={{ margin: 0 }}>Your photo is being checked.</p>
          )}
        </div>
      )}

      {driver && (
        <div className="card grid">
          <div className="row" style={{ alignItems: "center" }}>
            <h2 style={{ margin: 0, marginRight: "auto" }}>Your cars</h2>
            {changeable && !car && activeCars.length < 3 && (
              <button onClick={() => { setCar(EMPTY_CAR); setEditing(null); }}>Add a car</button>
            )}
          </div>
          {activeCars.length === 0 && !car && <p className="muted" style={{ margin: 0 }}>No cars yet. Add the car you will drive.</p>}
          {activeCars.map((v) => (
            <div key={v.id} className="grid" style={{ gap: 4, borderTop: "1px solid var(--line)", paddingTop: 8 }}>
              <div className="row" style={{ alignItems: "center" }}>
                <strong style={{ marginRight: "auto" }}>{vehicleName(v)} · {v.registration}</strong>
                <span className={`pill ${vehicleTone(v.status)}`}>{v.status_label}</span>
              </div>
              <span className="small">{v.passenger_seats} passenger seat{v.passenger_seats === 1 ? "" : "s"} · insured: {v.insured ? "yes" : "no"}</span>
              <span className="small"><Expiry date={v.rego_expires} label="Registration" /> · <Expiry date={v.wof_expires} label="WoF" /></span>
              {v.reason && <span className="small"><strong>Reason:</strong> {v.reason}</span>}
              {changeable && (retiring === v.id ? (
                <div className="row" style={{ gap: 6 }}>
                  <span className="small">Stop using this car? This cannot be undone.</span>
                  <button className="small" disabled={busy} onClick={() => retire(v)}>Yes, stop using it</button>
                  <button className="small" onClick={() => setRetiring(null)}>No</button>
                </div>
              ) : (
                <div className="row" style={{ gap: 6 }}>
                  <button className="small" onClick={() => { setCar(carForm(v)); setEditing(v.id); }} aria-label={`Change ${vehicleName(v)}`}>Change</button>
                  <button className="small" onClick={() => setRetiring(v.id)} aria-label={`Stop using ${vehicleName(v)}`}>Stop using</button>
                </div>
              ))}
            </div>
          ))}

          {car && (
            <form className="grid" onSubmit={saveCar} noValidate style={{ borderTop: "1px solid var(--line)", paddingTop: 8 }}>
              <h3 style={{ margin: 0 }}>{editing ? "Change car" : "Add a car"}</h3>
              <p className="small muted" style={{ margin: 0 }}>Any change means the car is checked again.</p>
              <div className="form-grid">
                <label>Make<input value={car.make} maxLength={40} onChange={(e) => setField("make", e.target.value)} placeholder="Toyota" /></label>
                <label>Model<input value={car.model} maxLength={40} onChange={(e) => setField("model", e.target.value)} placeholder="Corolla" /></label>
                <label>Year<input inputMode="numeric" value={car.year} onChange={(e) => setField("year", e.target.value)} placeholder="2015" /></label>
                <label>Colour<input value={car.colour} maxLength={30} onChange={(e) => setField("colour", e.target.value)} placeholder="Silver" /></label>
                <label>Number plate<input value={car.registration} maxLength={10} autoComplete="off" onChange={(e) => setField("registration", e.target.value)} placeholder="ABC123" /></label>
                <label>Passenger seats<input inputMode="numeric" value={car.passenger_seats} onChange={(e) => setField("passenger_seats", e.target.value)} placeholder="4" /></label>
                <label>Registration expires<input type="date" value={car.rego_expires} onChange={(e) => setField("rego_expires", e.target.value)} /></label>
                <label>WoF expires<input type="date" value={car.wof_expires} onChange={(e) => setField("wof_expires", e.target.value)} /></label>
              </div>
              <label className="row" style={{ gap: 8 }}>
                <input type="checkbox" checked={car.insured} onChange={(e) => setField("insured", e.target.checked)} />
                <span>This car has current insurance</span>
              </label>
              {Object.entries(errors).filter(([k]) => k !== "licence_number").map(([k, v]) => <p key={k} className="error">{v}</p>)}
              <p className="small muted" style={{ margin: 0 }}>Other students will only see the make, model and colour, never the number plate.</p>
              <div className="row">
                <button className="primary" disabled={busy}>Save car</button>
                <button type="button" onClick={() => { setCar(null); setEditing(null); }}>Cancel</button>
              </div>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
