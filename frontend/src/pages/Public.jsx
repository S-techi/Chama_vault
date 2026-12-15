import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Alert, Field, Modal, useAction } from "../ui";

function Shell({ title, sub, children }) {
  return (
    <div className="container py-4" style={{ maxWidth: 520 }}>
      <Link to="/" className="cv-brand d-block px-0">Chama<span>Vault</span></Link>
      <div className="cv-card">
        <h1 className="h3">{title}</h1>
        {sub && <p className="text-muted">{sub}</p>}
        {children}
      </div>
    </div>
  );
}

const bind = (form, set) => (k) => ({ value: form[k] ?? "", onChange: (e) => set({ ...form, [k]: e.target.value }) });

export function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ phone: "", password: "" });
  const [show, setShow] = useState(false);
  const [reset, setReset] = useState(false);
  const [run, { busy, error }] = useAction();
  const b = bind(f, setF);
  return (
    <Shell title="Sign in" sub="Use the M-Pesa phone number you registered with.">
      <form onSubmit={(e) => { e.preventDefault(); run(async () => { await login(f.phone, f.password); nav("/dashboard"); }); }}>
        <Alert>{error}</Alert>
        <Field label="Phone number"><input className="form-control" inputMode="tel" autoComplete="username" placeholder="0712 345 678" required {...b("phone")} /></Field>
        <Field label="Password">
          <div className="input-group">
            <input className="form-control" type={show ? "text" : "password"} autoComplete="current-password" required {...b("password")} />
            <button type="button" className="btn btn-quiet" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
          </div>
        </Field>
        <button className="btn btn-accent w-100" disabled={busy}>{busy ? "Signing in..." : "Sign in"}</button>
      </form>
      <div className="d-flex justify-content-between mt-3 small">
        <button className="btn btn-link p-0" onClick={() => setReset(true)}>Forgot password?</button>
        <Link to="/signup">Join with invite code</Link>
      </div>
      {reset && <ResetModal onClose={() => setReset(false)} />}
    </Shell>
  );
}

function ResetModal({ onClose }) {
  const [phone, setPhone] = useState("");
  const [msg, setMsg] = useState("");
  const [run, { busy, error }] = useAction();
  return (
    <Modal title="Reset password" onClose={onClose}>
      {msg ? <><p>{msg}</p><button className="btn btn-accent w-100" onClick={onClose}>Close</button></> : (
        <form onSubmit={(e) => { e.preventDefault(); run(async () => setMsg((await api("/auth/password-reset/", { method: "POST", auth: false, body: { phone_number: phone } })).detail)); }}>
          <Alert>{error}</Alert>
          <Field label="Phone number"><input className="form-control" value={phone} onChange={(e) => setPhone(e.target.value)} required /></Field>
          <button className="btn btn-accent w-100" disabled={busy}>Email me a reset link</button>
        </form>
      )}
    </Modal>
  );
}

export function ResetPassword() {
  const [q] = useSearchParams();
  const [pw, setPw] = useState("");
  const [done, setDone] = useState("");
  const [run, { busy, error }] = useAction();
  return (
    <Shell title="Choose a new password">
      {done ? <><p>{done}</p><Link className="btn btn-accent" to="/login">Sign in</Link></> : (
        <form onSubmit={(e) => { e.preventDefault(); run(async () => setDone((await api("/auth/password-reset/confirm/", { method: "POST", auth: false, body: { uid: q.get("uid"), token: q.get("token"), new_password: pw } })).detail)); }}>
          <Alert>{error}</Alert>
          <Field label="New password (8+ characters)"><input className="form-control" type="password" value={pw} onChange={(e) => setPw(e.target.value)} required /></Field>
          <button className="btn btn-accent w-100" disabled={busy}>Save password</button>
        </form>
      )}
    </Shell>
  );
}

export function Signup() {
  const [q] = useSearchParams();
  const [f, setF] = useState({ invite_code: q.get("code") || "" });
  const [done, setDone] = useState("");
  const [run, { busy, error }] = useAction();
  const b = bind(f, setF);
  if (done) return <Shell title="Thanks, you are on the list"><p>{done}</p><Link className="btn btn-accent" to="/login">Back to sign in</Link></Shell>;
  return (
    <Shell title="Join your chama" sub="After you submit, an official reviews your request. You can sign in once approved.">
      <form onSubmit={(e) => { e.preventDefault(); run(async () => setDone((await api("/auth/register/", { method: "POST", auth: false, body: { ...f, date_of_birth: f.date_of_birth || null } })).detail)); }}>
        <Alert>{error}</Alert>
        <Field label="Full name"><input className="form-control" required {...b("full_name")} /></Field>
        <Field label="M-Pesa phone number"><input className="form-control" inputMode="tel" required placeholder="0712 345 678" {...b("phone_number")} /></Field>
        <Field label="Email"><input className="form-control" type="email" required {...b("email")} /></Field>
        <Field label="Date of birth (optional)"><input className="form-control" type="date" {...b("date_of_birth")} /></Field>
        <div className="row"><div className="col-sm-6"><Field label="Password"><input className="form-control" type="password" required {...b("password")} /></Field></div>
          <div className="col-sm-6"><Field label="Confirm password"><input className="form-control" type="password" required {...b("confirm_password")} /></Field></div></div>
        <Field label="Invite code"><input className="form-control text-uppercase" required {...b("invite_code")} /></Field>
        <button className="btn btn-accent w-100" disabled={busy}>{busy ? "Submitting..." : "Request to join"}</button>
      </form>
    </Shell>
  );
}

export function Setup() {
  const { adopt } = useAuth();
  const nav = useNavigate();
  const [step, setStep] = useState(1);
  const [f, setF] = useState({ contribution_amount: 1000, due_day: 5, penalty_type: "FIXED", penalty_value: 100, loan_multiplier: 3, required_signatories: 2 });
  const [result, setResult] = useState(null);
  const [run, { busy, error }] = useAction();
  const b = bind(f, setF);
  if (result) return (
    <Shell title="Your chama is ready" sub="Share this invite code with members. They sign up, and you approve them.">
      <div className="cv-code text-center my-3">{result.invite_code}</div>
      <p className="text-muted small">You can rotate this code any time from the Secretary desk.</p>
      <button className="btn btn-accent w-100" onClick={() => { adopt(result); nav("/dashboard"); }}>Go to dashboard</button>
    </Shell>
  );
  const submit = () => run(async () => {
    const num = (k) => Number(f[k]);
    setResult(await api("/setup/", { method: "POST", auth: false, body: { ...f, group_name: f.group_name, contribution_amount: num("contribution_amount"), due_day: num("due_day"), penalty_value: num("penalty_value"), loan_multiplier: num("loan_multiplier"), required_signatories: num("required_signatories") } }));
  });
  return (
    <Shell title={`Set up your chama (step ${step} of 2)`} sub={step === 1 ? "Name the group and set its rules. You can change these later." : "Create the founding official account. You will be able to promote other officials inside the app."}>
      <Alert>{error}</Alert>
      {step === 1 ? (
        <form onSubmit={(e) => { e.preventDefault(); setStep(2); }}>
          <Field label="Group name"><input className="form-control" required {...b("group_name")} /></Field>
          <div className="row">
            <div className="col-6"><Field label="Monthly contribution (KES)"><input className="form-control" type="number" min="1" required {...b("contribution_amount")} /></Field></div>
            <div className="col-6"><Field label="Due day of month (1-28)"><input className="form-control" type="number" min="1" max="28" required {...b("due_day")} /></Field></div>
            <div className="col-6"><Field label="Late penalty type"><select className="form-select" {...b("penalty_type")}><option value="FIXED">Fixed amount</option><option value="PERCENT">Percent of contribution</option></select></Field></div>
            <div className="col-6"><Field label="Penalty value"><input className="form-control" type="number" min="0" required {...b("penalty_value")} /></Field></div>
            <div className="col-6"><Field label="Loan multiplier (x savings)"><input className="form-control" type="number" min="0" step="0.5" required {...b("loan_multiplier")} /></Field></div>
            <div className="col-6"><Field label="Signatures needed per loan"><input className="form-control" type="number" min="1" max="5" required {...b("required_signatories")} /></Field></div>
          </div>
          <button className="btn btn-accent w-100">Continue</button>
        </form>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <Field label="Your full name"><input className="form-control" required {...b("full_name")} /></Field>
          <Field label="M-Pesa phone number"><input className="form-control" required {...b("phone_number")} /></Field>
          <Field label="Email"><input className="form-control" type="email" required {...b("email")} /></Field>
          <div className="row"><div className="col-6"><Field label="Password"><input className="form-control" type="password" required {...b("password")} /></Field></div>
            <div className="col-6"><Field label="Confirm password"><input className="form-control" type="password" required {...b("confirm_password")} /></Field></div></div>
          <div className="d-flex gap-2"><button type="button" className="btn btn-quiet" onClick={() => setStep(1)}>Back</button><button className="btn btn-accent flex-grow-1" disabled={busy}>{busy ? "Creating..." : "Create chama"}</button></div>
        </form>
      )}
    </Shell>
  );
}
