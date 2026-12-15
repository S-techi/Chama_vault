import { useState } from "react";
import { api, download } from "../api";
import { Badge, Card, Empty, PayModal, Stat, day, kes, useLoad } from "../ui";

export default function Savings() {
  const [s, sm] = useLoad("/savings/summary/");
  const [rows, rm] = useLoad("/contributions/");
  const [cycles] = useLoad("/merry-go-round/");
  const [pay, setPay] = useState(false);
  const refresh = () => { sm.reload(); rm.reload(); };
  const m = s?.this_month;
  const hasPendingThisMonth = Boolean(
    m && rows?.some((r) => r.period === m.period && r.status === "PENDING")
  );
  const canPay = Boolean(m && !m.paid && !hasPendingThisMonth && Number(m.amount) > 0);

  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-3">
        <h1 className="h3 m-0">Savings and merry-go-round</h1>
        <button className="btn btn-quiet btn-sm" onClick={() => download("/statements/me/", "my-statement.csv")}>
          Download my statement
        </button>
      </div>
      {s && <div className="row g-3 mb-3">
        <div className="col-md-4"><Card><Stat label="Total savings" value={kes(s.total)} /></Card></div>
        <div className="col-md-4"><Card><Stat label="Available" value={kes(s.available)} tone="accent" /></Card></div>
        <div className="col-md-4"><Card><Stat label="Locked" value={kes(s.locked)} tone="locked" /></Card></div>
      </div>}
      {m && <Card
        title="This month"
        className="mb-3"
        actions={canPay && (
          <button className="btn btn-accent btn-sm" onClick={() => setPay(true)}>
            Pay {kes(Number(m.amount) + Number(m.penalty))} via M-Pesa
          </button>
        )}
      >
        <p className="mb-1">Contribution {kes(m.amount)}, due {day(m.due_date)}.</p>
        {m.paid ? (
          <Badge>PAID</Badge>
        ) : hasPendingThisMonth ? (
          <p className="text-warning mb-0">Payment pending confirmation in M-Pesa.</p>
        ) : m.overdue ? (
          <p className="text-danger mb-0">Late: penalty {kes(m.penalty)} is added to this payment.</p>
        ) : (
          <p className="text-muted mb-0">No penalty if paid by the due date.</p>
        )}
      </Card>}
      <div className="row g-3">
        <div className="col-lg-7"><Card title="Contribution history">
          {rows?.length ? <div className="table-responsive"><table className="table table-sm"><thead><tr><th>Period</th><th>Amount</th><th>Penalty</th><th>Status</th><th>Receipt</th></tr></thead><tbody>
            {rows.map((r) => <tr key={r.id}><td>{day(r.period)}</td><td>{kes(r.amount)}</td><td>{Number(r.penalty) ? kes(r.penalty) : "-"}</td><td><Badge>{r.status}</Badge></td><td className="text-muted">{r.mpesa_receipt || "-"}</td></tr>)}
          </tbody></table></div> : <Empty>No contributions yet. Pay your first one above.</Empty>}
        </Card></div>
        <div className="col-lg-5"><Card title="Rotation schedule">
          {cycles?.length ? <div className="table-responsive"><table className="table table-sm"><thead><tr><th>#</th><th>Member</th><th>Payout</th><th></th></tr></thead><tbody>
            {cycles.map((c) => <tr key={c.id}><td>{c.position}</td><td>{c.member_name}</td><td>{day(c.payout_date)}</td><td><Badge>{c.status}</Badge></td></tr>)}
          </tbody></table></div> : <Empty>The Secretary has not set a rotation yet.</Empty>}
        </Card></div>
      </div>
      {pay && <PayModal title="Pay monthly contribution" start={() => api("/contributions/pay/", { method: "POST" })} onClose={() => { setPay(false); refresh(); }} onDone={refresh} />}
    </>
  );
}