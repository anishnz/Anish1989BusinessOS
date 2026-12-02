import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../api";

/** Opened from the email link (task F.1): /app/verify-email?token=… */
export default function VerifyEmail() {
  const [params] = useSearchParams();
  const [message, setMessage] = useState("Checking your email…");
  const [ok, setOk] = useState<boolean | null>(null);
  const sent = useRef(false);

  useEffect(() => {
    if (sent.current) return; // React runs effects twice in development
    sent.current = true;
    const token = params.get("token") ?? "";
    api<{ detail: string }>("/api/farmconnect/verify-email/", { method: "POST", body: { token } })
      .then((r) => { setOk(true); setMessage(r.detail); })
      .catch((e) => { setOk(false); setMessage(e instanceof Error ? e.message : "Something went wrong."); });
  }, [params]);

  return (
    <div className="center">
      <div className="card login" role="status">
        <h1>{ok === null ? "One moment" : ok ? "Email checked" : "This link did not work"}</h1>
        <p className={ok === false ? "error" : ""}>{message}</p>
        <p className="small"><Link to="/login">Go to log in</Link></p>
      </div>
    </div>
  );
}
