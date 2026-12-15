import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Alert, Card, Field, useAction } from "../ui";

export default function Profile() {
  const { user, reload } = useAuth();
  const [f, setF] = useState({ full_name: user.full_name, phone_number: user.phone_number, email: user.email, date_of_birth: user.date_of_birth || "", notify_sms: user.notify_sms, notify_email: user.notify_email });
  const [pw, setPw] = useState({});
  const [ok, setOk] = useState("");
  const [run, { busy, error }] = useAction();
  const [run2, p2] = useAction();
  return (
    <>
      <h1 className="h3 mb-3">Profile</h1>
      <div className="row g-3">
        <div className="col-lg-6"><Card title="Your details">
          <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/auth/me/", { method: "PATCH", body: { ...f, date_of_birth: f.date_of_birth || null } }); await reload(); setOk("Saved."); }); }}>
            <Alert>{error}</Alert><Alert kind="success">{ok}</Alert>
            <Field label="Full name"><input className="form-control" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
            <Field label="M-Pesa phone number"><input className="form-control" value={f.phone_number} onChange={(e) => setF({ ...f, phone_number: e.target.value })} /></Field>
            <Field label="Email"><input className="form-control" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
            <Field label="Date of birth"><input className="form-control" type="date" value={f.date_of_birth} onChange={(e) => setF({ ...f, date_of_birth: e.target.value })} /></Field>
            <div className="form-check"><input id="sms" className="form-check-input" type="checkbox" checked={f.notify_sms} onChange={(e) => setF({ ...f, notify_sms: e.target.checked })} /><label htmlFor="sms" className="form-check-label">SMS reminders</label></div>
            <div className="form-check mb-3"><input id="em" className="form-check-input" type="checkbox" checked={f.notify_email} onChange={(e) => setF({ ...f, notify_email: e.target.checked })} /><label htmlFor="em" className="form-check-label">Email updates</label></div>
            <button className="btn btn-accent" disabled={busy}>Save changes</button>
          </form></Card></div>
        <div className="col-lg-6"><Card title="Change password">
          <form onSubmit={(e) => { e.preventDefault(); run2(async () => { await api("/auth/change-password/", { method: "POST", body: pw }); setPw({}); setOk("Password updated."); }); }}>
            <Alert>{p2.error}</Alert>
            {["current_password", "new_password", "confirm_password"].map((k) => <Field key={k} label={k.replace("_", " ").replace(/^./, (c) => c.toUpperCase())}><input className="form-control" type="password" value={pw[k] || ""} onChange={(e) => setPw({ ...pw, [k]: e.target.value })} required /></Field>)}
            <button className="btn btn-accent" disabled={p2.busy}>Update password</button>
          </form></Card></div>
      </div>
    </>
  );
}
