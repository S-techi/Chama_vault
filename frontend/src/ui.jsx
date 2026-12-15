import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

export const kes = (n) => `KES ${Number(n || 0).toLocaleString("en-KE", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
export const day = (d) => (d ? new Date(d).toLocaleDateString("en-KE", { day: "numeric", month: "short", year: "numeric" }) : "-");

const TONE = {
  PAID: "ok", SUCCESS: "ok", ACTIVE: "ok", APPROVED: "ok", ACCEPTED: "ok", PUBLISHED: "ok", REPAID: "ok", PAID_OUT: "ok", OPEN: "ok", YES: "ok", RELEASED: "ok",
  PENDING: "pending", PENDING_GUARANTORS: "pending", PENDING_TREASURER: "pending", PENDING_APPROVAL: "pending", DRAFT: "pending", UPCOMING: "pending", VOLUNTARY: "neutral", ABSTAIN: "neutral",
  FAILED: "bad", REJECTED: "bad", DECLINED: "bad", OVERDUE: "bad", PENALTY: "bad", COMPULSORY: "bad", NO: "bad", SUSPENDED: "bad", CLOSED: "neutral",
};
export function Badge({ children, tone }) {
  const label = String(children);
  return <span className={`cv-badge ${tone || TONE[label] || "neutral"}`}>{label.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase())}</span>;
}

export function Card({ title, actions, children, className = "" }) {
  return (
    <section className={`cv-card ${className}`}>
      {(title || actions) && <div className="d-flex justify-content-between align-items-start gap-2"><h2>{title}</h2><div>{actions}</div></div>}
      {children}
    </section>
  );
}

export function Stat({ label, value, tone = "" }) {
  return <div className={`cv-stat ${tone}`}><div className="label">{label}</div><div className="value">{value}</div></div>;
}

export function Alert({ kind = "danger", children }) {
  return children ? <div className={`alert alert-${kind} py-2`} role="alert">{children}</div> : null;
}

export function Modal({ title, onClose, children }) {
  useEffect(() => { const f = (e) => e.key === "Escape" && onClose(); window.addEventListener("keydown", f); return () => window.removeEventListener("keydown", f); }, [onClose]);
  return (
    <div className="cv-modal-back" onClick={onClose}>
      <div className="cv-modal" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="d-flex justify-content-between mb-3"><h3 className="m-0">{title}</h3><button className="btn-close btn-close-white" aria-label="Close" onClick={onClose} /></div>
        {children}
      </div>
    </div>
  );
}

export function Field({ label, children }) {
  return <div className="mb-3"><label className="form-label">{label}</label>{children}</div>;
}

export function Empty({ children }) { return <p className="text-muted mb-0">{children}</p>; }

/** Load data from the API; returns [data, {loading, error, reload}] */
export function useLoad(path, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const reload = useCallback(async () => {
    try { setError(""); setData(await api(path)); } catch (e) { setError(e.message); } finally { setLoading(false); }
  }, [path]); // eslint-disable-line
  useEffect(() => { reload(); }, [reload, ...deps]); // eslint-disable-line
  return [data, { loading, error, reload }];
}

/** Run an async action with busy/error state. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (fn) => {
    setBusy(true); setError("");
    try { return await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return [run, { busy, error, setError }];
}

/** STK Push modal. In mock mode it shows a "Simulate PIN entry" button; otherwise it polls for the callback. */
export function PayModal({ title, start, onClose, onDone }) {
  const [txn, setTxn] = useState(null);
  const [run, { busy, error }] = useAction();
  const mock = true; // mock endpoint returns 404 when MPESA_MOCK=0; the UI then just polls
  useEffect(() => {
    if (!txn || txn.status !== "PENDING") return;
    const t = setInterval(async () => { try { const x = await api(`/mpesa/transactions/${txn.id}/`); setTxn(x); if (x.status !== "PENDING") onDone?.(); } catch {} }, 3000);
    return () => clearInterval(t);
  }, [txn]); // eslint-disable-line
  return (
    <Modal title={title} onClose={onClose}>
      {!txn && <>
        <p className="text-muted">We will send an M-Pesa prompt to your registered phone number. Enter your PIN to pay.</p>
        <Alert>{error}</Alert>
        <button className="btn btn-accent w-100" disabled={busy} onClick={() => run(async () => setTxn(await start()))}>{busy ? "Sending prompt..." : "Send M-Pesa prompt"}</button>
      </>}
      {txn?.status === "PENDING" && <>
        <p>Check your phone and enter your M-Pesa PIN. This page updates when payment is confirmed.</p>
        <Alert>{error}</Alert>
        {mock && <button className="btn btn-quiet w-100" disabled={busy} onClick={() => run(async () => { setTxn(await api("/mpesa/mock-complete/", { method: "POST", body: { transaction_id: txn.id, success: true } })); onDone?.(); })}>Simulate PIN entry (sandbox only)</button>}
      </>}
      {txn?.status === "SUCCESS" && <><p><Badge>PAID</Badge> Receipt {txn.receipt}</p><button className="btn btn-accent w-100" onClick={onClose}>Done</button></>}
      {txn?.status === "FAILED" && <><Alert>{txn.result_desc || "Payment was not completed."}</Alert><button className="btn btn-quiet w-100" onClick={onClose}>Close</button></>}
    </Modal>
  );
}
