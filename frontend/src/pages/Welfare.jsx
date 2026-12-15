import { useState } from "react";
import { api } from "../api";
import { Badge, Card, Empty, Field, Modal, PayModal, day, kes, useLoad } from "../ui";

export default function Welfare() {
  const [list, lm] = useLoad("/welfare/");
  const [pay, setPay] = useState(null);
  const [amount, setAmount] = useState("");
  const [err, setErr] = useState("");

  const open = (c) => {
    const minReq = c.kind === "COMPULSORY" ? Number(c.pledge_per_member || 0) : 0;
    setAmount(c.kind === "COMPULSORY" ? String(minReq) : "");
    setErr("");
    setPay({ c, stage: "amount", minReq });
  };

  const handleContinue = () => {
    const num = Number(amount);
    const minReq = pay?.minReq || 0;
    if (!num || Number.isNaN(num) || num <= 0) {
      setErr("Enter an amount greater than zero.");
      return;
    }
    if (pay?.c?.kind === "COMPULSORY" && minReq > 0 && num < minReq) {
      setErr(`Minimum contribution for this compulsory welfare is ${kes(minReq)}. You can enter ${kes(minReq)} or more.`);
      return;
    }
    setErr("");
    setPay({ ...pay, stage: "pay" });
  };

  return (
    <>
      <h1 className="h3 mb-3">Welfare and events</h1>
      <div className="row g-3">
        {list?.length ? list.map((c) => {
          const pct = c.target_amount > 0 ? Math.min(100, (c.raised / c.target_amount) * 100) : 0;
          const late = c.kind === "COMPULSORY" && c.is_open && c.due_date && new Date(c.due_date) < new Date() && Number(c.my_paid) < Number(c.pledge_per_member);
          return (
            <div className="col-md-6" key={c.id}><Card className="h-100">
              <div className="d-flex justify-content-between"><h3 className="h5">{c.title}</h3><div className="d-flex gap-1"><Badge>{c.kind}</Badge>{!c.is_open && <Badge>CLOSED</Badge>}</div></div>
              <p className="text-muted">{c.description}</p>
              {c.kind === "COMPULSORY" ? <p className="mb-2">Your pledge: <strong>{kes(c.pledge_per_member)}</strong>{c.due_date && <> by {day(c.due_date)}</>} {Number(c.my_paid) >= Number(c.pledge_per_member) ? <Badge>PAID</Badge> : late ? <Badge>OVERDUE</Badge> : <Badge>PENDING</Badge>}</p>
                : <p className="mb-2 text-muted">Give what you can. There is no deadline and no penalty.</p>}
              {c.target_amount > 0 && <><div className="cv-progress mb-1"><div style={{ width: `${pct}%` }} /></div></>}
              <div className="small text-muted mb-3">{kes(c.raised)} raised{c.target_amount > 0 && ` of ${kes(c.target_amount)}`} from {c.contributors} member(s). You gave {kes(c.my_paid)}.</div>
              {c.is_open && <button className="btn btn-accent btn-sm" onClick={() => open(c)}>Contribute</button>}
            </Card></div>);
        }) : <div className="col-12"><Card><Empty>No campaigns yet. Officials can start one from the Treasurer desk.</Empty></Card></div>}
      </div>
      {pay?.stage === "amount" && <Modal title={`Contribute: ${pay.c.title}`} onClose={() => { setErr(""); setPay(null); }}>
        <Field label={pay.c.kind === "COMPULSORY" && pay.minReq > 0 ? `Amount (KES) — min ${kes(pay.minReq)}` : "Amount (KES)"}>
          <input
            className="form-control"
            type="number"
            min={pay.c.kind === "COMPULSORY" && pay.minReq > 0 ? pay.minReq : 1}
            step="any"
            value={amount}
            onChange={(e) => { setAmount(e.target.value); setErr(""); }}
          />
        </Field>
        {err && <div className="text-danger small mb-2">{err}</div>}
        <button className="btn btn-accent w-100" disabled={!Number(amount)} onClick={handleContinue}>Continue to M-Pesa</button>
      </Modal>}
      {pay?.stage === "pay" && <PayModal title="Welfare contribution" start={() => api(`/welfare/${pay.c.id}/contribute/`, { method: "POST", body: { amount: Number(amount) } })} onClose={() => { setPay(null); lm.reload(); }} onDone={lm.reload} />}
    </>
  );
}