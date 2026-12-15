import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Alert, Badge, Card, Empty, Field, Modal, PayModal, Stat, day, kes, useAction, useLoad } from "../ui";

const STEP = {
  PENDING_GUARANTORS: "Waiting for guarantors",
  PENDING_TREASURER: "Treasurer review",
  PENDING_APPROVAL: "Waiting for signatures",
  ACTIVE: "Repaying",
  REPAID: "Repaid",
  REJECTED: "Rejected",
  CANCELLED: "Cancelled",
};

const CANCELLABLE = new Set(["PENDING_GUARANTORS", "PENDING_TREASURER", "PENDING_APPROVAL"]);

export default function Loans() {
  const { user } = useAuth();
  const [loans, lm] = useLoad("/loans/");
  const [el, em] = useLoad("/loans/eligibility/");
  const [gr, gm] = useLoad("/loans/guarantor-requests/");
  const [dir] = useLoad("/members/directory/");
  const [apply, setApply] = useState(false);
  const [repay, setRepay] = useState(null);
  const [run, { busy, error }] = useAction();

  const all = () => {
    lm.reload();
    em.reload();
    gm.reload();
  };

  const answer = (id, accept) =>
    run(async () => {
      await api(`/loans/guarantees/${id}/respond/`, { method: "POST", body: { accept } });
      all();
    });

  const cancelLoan = (id) => {
    if (!window.confirm("Cancel this loan application? Any locked guarantor savings will be released.")) return;
    run(async () => {
      await api(`/loans/${id}/cancel/`, { method: "POST" });
      all();
    });
  };

  const pending = gr?.requests.filter((r) => r.status === "PENDING") || [];
  const accepted = gr?.requests.filter((r) => r.status === "ACCEPTED") || [];
  const past = gr?.requests.filter((r) => !["PENDING", "ACCEPTED"].includes(r.status)) || [];
  const eligibleGuarantors = (dir || []).filter((m) => m.id !== user?.id);

  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-3">
        <h1 className="h3 m-0">Loans and guarantees</h1>
        <button className="btn btn-accent btn-sm" onClick={() => setApply(true)}>
          Apply for a loan
        </button>
      </div>

      {el && (
        <div className="row g-3 mb-3">
          <div className="col-md-4">
            <Card>
              <Stat label="Maximum loan" value={kes(el.max_loan)} tone="accent" />
              <div className="small text-muted">{el.multiplier}x your savings</div>
            </Card>
          </div>
          <div className="col-md-4">
            <Card>
              <Stat label="Available savings" value={kes(el.available_savings)} />
            </Card>
          </div>
          <div className="col-md-4">
            <Card>
              <Stat label="Interest" value={`${el.interest_percent}%`} />
              <div className="small text-muted">flat, on principal</div>
            </Card>
          </div>
        </div>
      )}

      <Alert>{error}</Alert>

      <Card title="Guarantor requests" className="mb-3">
        {pending.length ? (
          pending.map((r) => (
            <div
              key={r.id}
              className="d-flex flex-wrap justify-content-between align-items-center border-bottom border-secondary-subtle py-2 gap-2"
            >
              <div>
                <strong>{r.borrower_name}</strong> asks you to guarantee {kes(r.principal)}.
                <div className="small text-muted">
                  Accepting locks <strong className="text-warning">{kes(r.amount_locked)}</strong> of your free savings (
                  {kes(gr.available_savings)} available) until the loan is repaid.
                </div>
              </div>
              <div className="d-flex gap-2">
                <button className="btn btn-accent btn-sm" disabled={busy} onClick={() => answer(r.id, true)}>
                  Accept and lock
                </button>
                <button className="btn btn-quiet btn-sm" disabled={busy} onClick={() => answer(r.id, false)}>
                  Decline
                </button>
              </div>
            </div>
          ))
        ) : (
          <Empty>No one is waiting on you.</Empty>
        )}

        {accepted.length > 0 && (
          <div className="mt-3 pt-2 border-top border-secondary-subtle small text-muted">
            Active guarantees ({accepted.length}):{" "}
            {accepted.map((r) => `${r.borrower_name} (${kes(r.amount_locked)})`).join(", ")}
          </div>
        )}

        {past.length > 0 && (
          <div className="mt-2 small text-muted">
            Past requests:{" "}
            {past.map((r) => `${r.borrower_name} — ${kes(r.amount_locked)} (${r.status.toLowerCase()})`).join(", ")}
          </div>
        )}
      </Card>

      <Card title="My loans">
        {loans?.length ? (
          loans.map((l) => (
            <div key={l.id} className="mb-3 pb-3 border-bottom border-secondary-subtle">
              <div className="d-flex justify-content-between flex-wrap gap-2">
                <div>
                  <strong>{kes(l.principal)}</strong> over {l.term_months} months <Badge>{l.status}</Badge>
                </div>
                <div className="d-flex gap-2">
                  {CANCELLABLE.has(l.status) && (
                    <button className="btn btn-quiet btn-sm" disabled={busy} onClick={() => cancelLoan(l.id)}>
                      Cancel application
                    </button>
                  )}
                  {l.status === "ACTIVE" && (
                    <button className="btn btn-accent btn-sm" onClick={() => setRepay(l)}>
                      Repay via M-Pesa
                    </button>
                  )}
                </div>
              </div>
              <div className="small text-muted">
                {STEP[l.status]}
                {l.status === "PENDING_APPROVAL" && ` (${l.signatures} signed)`}
                {l.rejection_reason && `: ${l.rejection_reason}`}
              </div>
              {["ACTIVE", "REPAID"].includes(l.status) && (
                <>
                  <div className="cv-progress my-2">
                    <div style={{ width: `${Math.min(100, (l.amount_repaid / l.total_repayable) * 100)}%` }} />
                  </div>
                  <div className="small">
                    Repaid {kes(l.amount_repaid)} of {kes(l.total_repayable)}. Balance {kes(l.balance)}.
                  </div>
                  <Schedule id={l.id} />
                </>
              )}
              {l.guarantors.length > 0 && (
                <div className="small text-muted mt-1">
                  Guarantors:{" "}
                  {l.guarantors
                    .map((g) => `${g.guarantor_name} — ${kes(g.amount_locked)} (${g.status.toLowerCase()})`)
                    .join(", ")}
                </div>
              )}
            </div>
          ))
        ) : (
          <Empty>You have no loans. Apply above when you need one.</Empty>
        )}
      </Card>

      {apply && (
        <ApplyModal
          el={el}
          fallbackDir={eligibleGuarantors}
          onClose={() => setApply(false)}
          onDone={() => {
            setApply(false);
            all();
          }}
        />
      )}
      {repay && (
        <PayModal
          title="Repay loan"
          start={() => api(`/loans/${repay.id}/repay/`, { method: "POST", body: { amount: repay.balance } })}
          onClose={() => {
            setRepay(null);
            all();
          }}
          onDone={all}
        />
      )}
    </>
  );
}

function Schedule({ id }) {
  const [rows, setRows] = useState(null);
  const toggle = async () => setRows(rows ? null : await api(`/loans/${id}/schedule/`));
  return (
    <>
      <button className="btn btn-link btn-sm p-0" onClick={toggle}>
        {rows ? "Hide" : "Show"} repayment schedule
      </button>
      {rows && (
        <table className="table table-sm mt-2">
          <tbody>
            {rows.map((r) => (
              <tr key={r.no}>
                <td>{r.no}</td>
                <td>{day(r.due_date)}</td>
                <td>{kes(r.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

function GuarantorRow({ g, index, gs, setGs, fallbackDir }) {
  const [candidates, setCandidates] = useState(fallbackDir);

  useEffect(() => {
    let active = true;
    const amt = Number(g.amount);
    const url = amt > 0 ? `/members/directory/?min_cover=${encodeURIComponent(amt)}` : "/members/directory/";
    api(url)
      .then((list) => {
        if (!active) return;
        const filtered = (list || []).filter((m) => m.id !== undefined);
        setCandidates(filtered);
        if (g.guarantor && !filtered.some((m) => String(m.id) === String(g.guarantor))) {
          setGs((prev) => prev.map((x, j) => (j === index ? { ...x, guarantor: "" } : x)));
        }
      })
      .catch(() => {
        if (active) setCandidates(fallbackDir);
      });
    return () => {
      active = false;
    };
  }, [g.amount, fallbackDir]);

  const pickedIds = new Set(gs.filter((_, idx) => idx !== index).map((x) => String(x.guarantor)));
  const options = candidates.filter((m) => !pickedIds.has(String(m.id)));

  return (
    <div className="row g-2 mb-2">
      <div className="col-7">
        <select
          className="form-select"
          value={g.guarantor}
          onChange={(e) => setGs(gs.map((x, j) => (j === index ? { ...x, guarantor: e.target.value } : x)))}
        >
          <option value="">Choose a member</option>
          {options.map((m) => (
            <option key={m.id} value={m.id}>
              {m.full_name}
            </option>
          ))}
        </select>
      </div>
      <div className="col-5">
        <input
          className="form-control"
          type="number"
          min="1"
          placeholder="Amount"
          value={g.amount}
          onChange={(e) => setGs(gs.map((x, j) => (j === index ? { ...x, amount: e.target.value } : x)))}
        />
      </div>
    </div>
  );
}

function ApplyModal({ el, fallbackDir, onClose, onDone }) {
  const [f, setF] = useState({ principal: "", term_months: 6, purpose: "" });
  const [gs, setGs] = useState([{ guarantor: "", amount: "" }]);
  const [need, setNeed] = useState(null);
  const [run, { busy, error }] = useAction();

  const check = async (principal) => {
    setF({ ...f, principal });
    if (Number(principal) > 0) {
      try {
        setNeed((await api(`/loans/eligibility/?principal=${principal}`)).required_cover);
      } catch {
        setNeed(null);
      }
    } else {
      setNeed(null);
    }
  };

  const enteredCover = gs.reduce((sum, g) => sum + (g.guarantor && Number(g.amount) > 0 ? Number(g.amount) : 0), 0);
  const remainingCover = need !== null ? Math.max(0, Number(need) - enteredCover) : 0;

  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      await api("/loans/", {
        method: "POST",
        body: {
          ...f,
          principal: Number(f.principal),
          term_months: Number(f.term_months),
          guarantors: gs
            .filter((g) => g.guarantor && g.amount)
            .map((g) => ({ guarantor: Number(g.guarantor), amount: Number(g.amount) })),
        },
      });
      onDone();
    });
  };

  return (
    <Modal title="Apply for a loan" onClose={onClose}>
      <form onSubmit={submit}>
        <Alert>{error}</Alert>
        <p className="small text-muted">You can borrow up to {kes(el?.max_loan)}.</p>
        <Field label="Amount (KES)">
          <input
            className="form-control"
            type="number"
            min="1"
            required
            value={f.principal}
            onChange={(e) => check(e.target.value)}
          />
        </Field>
        <div className="row">
          <div className="col-6">
            <Field label="Months to repay">
              <input
                className="form-control"
                type="number"
                min="1"
                max="36"
                value={f.term_months}
                onChange={(e) => setF({ ...f, term_months: e.target.value })}
              />
            </Field>
          </div>
          <div className="col-6">
            <Field label="Purpose">
              <input
                className="form-control"
                value={f.purpose}
                onChange={(e) => setF({ ...f, purpose: e.target.value })}
              />
            </Field>
          </div>
        </div>
        {need !== null && (
          <div className="small mb-2">
            {Number(need) > 0 ? (
              <span className={remainingCover > 0 ? "text-warning" : "text-success"}>
                Required guarantor cover: {kes(need)} • Entered: {kes(enteredCover)} •{" "}
                {remainingCover > 0 ? `Still needed: ${kes(remainingCover)}` : "Cover met"}
              </span>
            ) : (
              <span className="text-success">Your own savings cover this loan. Guarantors are optional.</span>
            )}
          </div>
        )}
        {gs.map((g, i) => (
          <GuarantorRow key={i} g={g} index={i} gs={gs} setGs={setGs} fallbackDir={fallbackDir} />
        ))}
        <button
          type="button"
          className="btn btn-link btn-sm p-0 mb-3"
          onClick={() => setGs([...gs, { guarantor: "", amount: "" }])}
        >
          Add another guarantor
        </button>
        <button className="btn btn-accent w-100" disabled={busy}>
          {busy ? "Submitting..." : "Submit application"}
        </button>
      </form>
    </Modal>
  );
}