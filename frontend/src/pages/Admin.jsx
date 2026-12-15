import { useState } from "react";
import { api, download } from "../api";
import { useAuth } from "../auth";
import { Alert, Badge, Card, Empty, Field, Stat, day, kes, useAction, useLoad } from "../ui";

const set = (f, setF, k) => ({ value: f[k] ?? "", onChange: (e) => setF({ ...f, [k]: e.target.value }) });

function getOutcome(tally) {
  const yes = tally?.YES || 0;
  const no = tally?.NO || 0;
  const abstain = tally?.ABSTAIN || 0;
  if (yes + no + abstain === 0) return { label: "No votes cast", tone: "neutral" };
  if (yes === 0 && no === 0) return { label: "Abstained only", tone: "neutral" };
  if (yes > no) return { label: "Passed", tone: "ok" };
  if (no > yes) return { label: "Rejected", tone: "bad" };
  return { label: "Tied", tone: "pending" };
}

// ---------------------------------------------------------------- Secretary
export function Secretary() {
  const { user } = useAuth();
  const [run, { busy, error }] = useAction();
  const [pending, pm] = useLoad("/members/pending/");
  const [group, gm] = useLoad("/group/");
  const [minutes, mm] = useLoad("/minutes/");
  const [cycles, cm] = useLoad("/merry-go-round/");
  const [polls, polm] = useLoad("/proposals/");
  const [mf, setMf] = useState({});
  const [rot, setRot] = useState({ shuffle: true });
  const [pf, setPf] = useState({});
  const decide = (id, what) => run(async () => { await api(`/members/${id}/${what}/`, { method: "POST" }); pm.reload(); });
  const closePoll = (id) => run(async () => { await api(`/proposals/${id}/close/`, { method: "POST" }); polm.reload(); });

  return (
    <>
      <h1 className="h3 mb-3">Secretary desk</h1>
      <Alert>{error}</Alert>
      {user.can_approve_members && (
        <div className="row g-3 mb-3">
          <div className="col-lg-7">
            <Card title="Approval queue">
              {pending?.length ? (
                pending.map((p) => (
                  <div key={p.id} className="d-flex justify-content-between align-items-center py-2 border-bottom border-secondary-subtle">
                    <div>
                      {p.full_name}
                      <div className="small text-muted">{p.phone_number} {p.email}</div>
                    </div>
                    <div className="d-flex gap-2">
                      <button className="btn btn-accent btn-sm" disabled={busy} onClick={() => decide(p.id, "approve")}>Approve</button>
                      <button className="btn btn-quiet btn-sm" disabled={busy} onClick={() => decide(p.id, "reject")}>Reject</button>
                    </div>
                  </div>
                ))
              ) : (
                <Empty>No sign-ups waiting.</Empty>
              )}
            </Card>
          </div>
          <div className="col-lg-5">
            <Card title="Invite code">
              <div className="cv-code mb-2">{group?.invite_code}</div>
              <p className="small text-muted">Anyone with this code can request to join. New requests still need your approval. Rotate it if it leaks.</p>
              <button
                className="btn btn-quiet btn-sm"
                disabled={busy}
                onClick={() => {
                  if (window.confirm("Old code stops working immediately. Continue?")) {
                    run(async () => { await api("/group/invite/regenerate/", { method: "POST" }); gm.reload(); });
                  }
                }}
              >
                Regenerate code
              </button>
            </Card>
          </div>
        </div>
      )}
      {user.can_approve_members && (
        <Card title="Merry-go-round schedule" className="mb-3">
          <form className="row g-2 align-items-end mb-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/merry-go-round/generate/", { method: "POST", body: rot }); cm.reload(); }); }}>
            <div className="col-md-4">
              <label className="form-label">First payout date</label>
              <input type="date" required className="form-control" {...set(rot, setRot, "start_date")} />
            </div>
            <div className="col-md-4">
              <div className="form-check">
                <input id="shuf" type="checkbox" className="form-check-input" checked={!!rot.shuffle} onChange={(e) => setRot({ ...rot, shuffle: e.target.checked })} />
                <label htmlFor="shuf" className="form-check-label">Draw order randomly</label>
              </div>
            </div>
            <div className="col-md-4">
              <button className="btn btn-accent w-100" disabled={busy}>Create new cycle</button>
            </div>
          </form>
          {cycles?.length ? (
            <div className="table-responsive">
              <table className="table table-sm">
                <thead>
                  <tr><th>Cycle</th><th>#</th><th>Member</th><th>Date</th><th>Pot</th><th></th></tr>
                </thead>
                <tbody>
                  {cycles.map((c) => (
                    <tr key={c.id}>
                      <td>{c.cycle_number}</td>
                      <td>{c.position}</td>
                      <td>{c.member_name}</td>
                      <td>{day(c.payout_date)}</td>
                      <td>{kes(c.amount)}</td>
                      <td><Badge>{c.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty>No rotation yet.</Empty>
          )}
        </Card>
      )}
      {user.can_publish_minutes && (
        <div className="row g-3">
          <div className="col-lg-6">
            <Card title="New meeting minutes">
              <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/minutes/", { method: "POST", body: mf }); setMf({}); mm.reload(); }); }}>
                <Field label="Title"><input className="form-control" required {...set(mf, setMf, "title")} /></Field>
                <Field label="Meeting date"><input className="form-control" type="date" required {...set(mf, setMf, "meeting_date")} /></Field>
                <Field label="Attendees"><textarea className="form-control" rows="2" {...set(mf, setMf, "attendees")} /></Field>
                <Field label="Agenda and decisions"><textarea className="form-control" rows="4" {...set(mf, setMf, "agenda_decisions")} /></Field>
                <Field label="Action items"><textarea className="form-control" rows="2" {...set(mf, setMf, "action_items")} /></Field>
                <button className="btn btn-accent" disabled={busy}>Save draft</button>
              </form>
            </Card>
          </div>
          <div className="col-lg-6">
            <Card title="Minutes">
              {minutes?.length ? (
                minutes.map((m) => (
                  <div key={m.id} className="d-flex justify-content-between align-items-center py-2 border-bottom border-secondary-subtle">
                    <div>
                      {m.title}
                      <div className="small text-muted">{day(m.meeting_date)}</div>
                    </div>
                    {m.status === "DRAFT" ? (
                      <button className="btn btn-accent btn-sm" disabled={busy} onClick={() => run(async () => { await api(`/minutes/${m.id}/publish/`, { method: "POST" }); mm.reload(); })}>Publish</button>
                    ) : (
                      <Badge>PUBLISHED</Badge>
                    )}
                  </div>
                ))
              ) : (
                <Empty>No minutes yet.</Empty>
              )}
            </Card>
            <Card title="Start a vote" className="mt-3">
              <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/proposals/", { method: "POST", body: { ...pf, closes_at: new Date(pf.closes_at).toISOString() } }); setPf({}); polm.reload(); }); }}>
                <Field label="Question"><input className="form-control" required {...set(pf, setPf, "title")} /></Field>
                <Field label="Details"><textarea className="form-control" rows="2" {...set(pf, setPf, "description")} /></Field>
                <Field label="Voting closes"><input type="datetime-local" className="form-control" required {...set(pf, setPf, "closes_at")} /></Field>
                <button className="btn btn-quiet" disabled={busy}>Open vote</button>
              </form>
              <div className="mt-3 pt-3 border-top border-secondary-subtle">
                <div className="small text-muted mb-2">Active and closed votes</div>
                {polls?.length ? (
                  polls.map((p) => {
                    const tally = p.results || { YES: 0, NO: 0, ABSTAIN: 0 };
                    const outcome = getOutcome(tally);
                    return (
                      <div key={p.id} className="d-flex justify-content-between align-items-center gap-2 py-2 border-bottom border-secondary-subtle">
                        <div>
                          <strong className="small">{p.title}</strong>
                          <div className="small text-muted">
                            Yes {tally.YES} / No {tally.NO} / Abstain {tally.ABSTAIN}
                          </div>
                        </div>
                        {p.is_open ? (
                          <button className="btn btn-quiet btn-sm" disabled={busy} onClick={() => closePoll(p.id)}>
                            Close poll
                          </button>
                        ) : (
                          <span className={`cv-badge ${outcome.tone}`}>{outcome.label}</span>
                        )}
                      </div>
                    );
                  })
                ) : (
                  <Empty>No votes yet.</Empty>
                )}
              </div>
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

// ---------------------------------------------------------------- M-Pesa reconciliation
function MpesaReconciliation({ txns, campaigns, onReload }) {
  const [tab, setTab] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");

  const list = txns || [];
  const byStatus = statusFilter === "ALL" ? list : list.filter((t) => t.status === statusFilter);

  const savingsTxns = byStatus.filter((t) => t.purpose === "CONTRIBUTION");
  const welfareTxns = byStatus.filter((t) => t.purpose === "WELFARE");
  const loanTxns = byStatus.filter((t) => t.purpose === "LOAN_REPAYMENT");

  const sumRows = (rows) => rows.reduce((acc, r) => acc + Number(r.amount || 0), 0);

  const welfareLabel = (t) => {
    if (t.welfare_title) return t.welfare_title;
    const match = (campaigns || []).find((c) => c.title && t.result_desc && t.result_desc.includes(c.title));
    if (match) return match.title;
    if (t.welfare_kind) return `Welfare (${t.welfare_kind.toLowerCase()})`;
    return "Welfare campaign";
  };

  const renderTable = (rows, { showWelfare = false, emptyText = "No transactions here." } = {}) =>
    rows.length ? (
      <div className="table-responsive rounded border border-secondary-subtle" style={{ maxHeight: 280 }}>
        <table className="table table-sm table-hover align-middle mb-0">
          <thead>
            <tr className="small text-muted">
              <th className="ps-2">Member</th>
              <th className="text-end text-nowrap">Amount</th>
              {showWelfare && <th>Campaign</th>}
              <th className="text-nowrap">Status</th>
              <th className="pe-2 text-nowrap">Receipt</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <tr key={t.id}>
                <td className="ps-2 fw-medium">{t.member}</td>
                <td className="text-end text-nowrap">{kes(t.amount)}</td>
                {showWelfare && (
                  <td>
                    <span className="d-block">{welfareLabel(t)}</span>
                    {t.welfare_kind && (
                      <span className="small text-muted">{t.welfare_kind.toLowerCase()}</span>
                    )}
                  </td>
                )}
                <td className="text-nowrap"><Badge>{t.status}</Badge></td>
                <td className="pe-2 small text-muted text-nowrap">{t.receipt || "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    ) : (
      <div className="rounded border border-secondary-subtle px-3 py-2">
        <Empty>{emptyText}</Empty>
      </div>
    );

  const renderSection = (label, rows, opts) => (
    <div>
      <div className="d-flex justify-content-between align-items-baseline mb-1">
        <span className="small fw-semibold">{label}</span>
        <span className="small text-muted text-nowrap">
          {rows.length} {rows.length === 1 ? "entry" : "entries"} · {kes(sumRows(rows))}
        </span>
      </div>
      {renderTable(rows, opts)}
    </div>
  );

  return (
    <Card
      title="M-Pesa reconciliation"
      actions={
        <div className="d-flex gap-2 align-items-center">
          <select
            aria-label="Filter by payment status"
            className="form-select form-select-sm"
            style={{ width: "auto" }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="ALL">All statuses</option>
            <option value="SUCCESS">Success</option>
            <option value="PENDING">Pending</option>
            <option value="FAILED">Failed</option>
          </select>
          <button type="button" className="btn btn-quiet btn-sm" onClick={onReload}>Refresh</button>
        </div>
      }
    >
      <div className="d-flex flex-wrap gap-1 pb-2 mb-3 border-bottom border-secondary-subtle">
        {[
          ["ALL", `All (${byStatus.length})`],
          ["CONTRIBUTION", `Savings (${savingsTxns.length})`],
          ["WELFARE", `Welfare (${welfareTxns.length})`],
          ["LOAN_REPAYMENT", `Loans (${loanTxns.length})`],
        ].map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={`btn btn-sm ${tab === key ? "btn-accent" : "btn-quiet"}`}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {!list.length ? (
        <Empty>No payments yet.</Empty>
      ) : tab === "ALL" ? (
        <div className="d-flex flex-column gap-3">
          {renderSection("Savings contributions", savingsTxns, { emptyText: "No savings M-Pesa payments." })}
          {renderSection("Welfare contributions", welfareTxns, { showWelfare: true, emptyText: "No welfare M-Pesa payments." })}
          {renderSection("Loan repayments", loanTxns, { emptyText: "No loan repayment M-Pesa payments." })}
        </div>
      ) : tab === "CONTRIBUTION" ? (
        renderSection("Savings contributions", savingsTxns, { emptyText: "No savings M-Pesa payments." })
      ) : tab === "WELFARE" ? (
        renderSection("Welfare contributions", welfareTxns, { showWelfare: true, emptyText: "No welfare M-Pesa payments." })
      ) : (
        renderSection("Loan repayments", loanTxns, { emptyText: "No loan repayment M-Pesa payments." })
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- Treasurer
export function Treasurer() {
  const [run, { busy, error }] = useAction();
  const [members] = useLoad("/members/");
  const [txns, tm] = useLoad("/mpesa/transactions/");
  const [campaigns, cam] = useLoad("/welfare/");
  const [pen] = useLoad("/contributions/?all=1&penalties=1");
  const [queue, qm] = useLoad("/loans/queue/");
  const [cycles, cm] = useLoad("/merry-go-round/");
  const [cf, setCf] = useState({ kind: "COMPULSORY" });
  const pool = (members || []).reduce((a, m) => a + Number(m.total_savings), 0);
  const review = (id, approve) => run(async () => {
    const reason = approve ? "" : window.prompt("Reason for rejecting?") || "Rejected";
    await api(`/loans/${id}/review/`, { method: "POST", body: { approve, reason } });
    qm.reload();
  });
  const toReview = queue?.loans.filter((l) => l.status === "PENDING_TREASURER") || [];

  return (
    <>
      <div className="d-flex justify-content-between align-items-center mb-3">
        <h1 className="h3 m-0">Treasurer desk</h1>
        <button className="btn btn-quiet btn-sm" onClick={() => download("/statements/group/", "group-statement.csv")}>Export group statement (CSV)</button>
      </div>
      <Alert>{error}</Alert>
      <div className="row g-3 mb-3">
        <div className="col-md-4"><Card><Stat label="Group savings pool" value={kes(pool)} tone="accent" /></Card></div>
        <div className="col-md-4"><Card><Stat label="M-Pesa awaiting confirmation" value={txns?.filter((t) => t.status === "PENDING").length ?? 0} /></Card></div>
        <div className="col-md-4"><Card><Stat label="Loans to review" value={toReview.length} /></Card></div>
      </div>
      <Card title="Loan financial review" className="mb-3">
        {toReview.length ? (
          toReview.map((l) => (
            <div key={l.id} className="d-flex flex-wrap justify-content-between align-items-center py-2 border-bottom border-secondary-subtle gap-2">
              <div>
                <strong>{l.borrower_name}</strong>: {kes(l.principal)} over {l.term_months} months
                <div className="small text-muted">
                  {l.purpose} Guarantors: {l.guarantors.filter((g) => g.status === "ACCEPTED").map((g) => `${g.guarantor_name} ${kes(g.amount_locked)}`).join(", ") || "none needed"}
                </div>
              </div>
              <div className="d-flex gap-2">
                <button className="btn btn-accent btn-sm" disabled={busy} onClick={() => review(l.id, true)}>Pass to signatories</button>
                <button className="btn btn-quiet btn-sm" disabled={busy} onClick={() => review(l.id, false)}>Reject</button>
              </div>
            </div>
          ))
        ) : (
          <Empty>Nothing waiting for review.</Empty>
        )}
      </Card>
      <div className="row g-3 mb-3">
        <div className="col-lg-6">
          <MpesaReconciliation
            txns={txns}
            campaigns={campaigns}
            onReload={() => { tm.reload(); cam.reload(); }}
          />
        </div>
        <div className="col-lg-6">
          <Card title="Penalty log">
            {pen?.length ? (
              <table className="table table-sm">
                <thead>
                  <tr><th>Member</th><th>Period</th><th>Penalty</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {pen.map((p) => (
                    <tr key={p.id}>
                      <td>{p.member}</td>
                      <td>{day(p.period)}</td>
                      <td>{kes(p.penalty)}</td>
                      <td><Badge>{p.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <Empty>No penalties charged.</Empty>
            )}
          </Card>
        </div>
      </div>
      <div className="row g-3">
        <div className="col-lg-6">
          <Card title="Mark payouts made">
            {cycles?.filter((c) => c.status === "UPCOMING").slice(0, 6).map((c) => (
              <div key={c.id} className="d-flex justify-content-between align-items-center py-1">
                <span>{c.member_name} <span className="small text-muted">{day(c.payout_date)}, {kes(c.amount)}</span></span>
                <button className="btn btn-quiet btn-sm" disabled={busy} onClick={() => run(async () => { await api(`/merry-go-round/${c.id}/mark-paid/`, { method: "POST" }); cm.reload(); })}>Mark paid out</button>
              </div>
            )) || null}
            {!cycles?.some((c) => c.status === "UPCOMING") && <Empty>No upcoming payouts.</Empty>}
          </Card>
        </div>
        <div className="col-lg-6">
          <Card title="New welfare campaign">
            <form onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/welfare/", { method: "POST", body: { ...cf, pledge_per_member: Number(cf.pledge_per_member || 0), target_amount: Number(cf.target_amount || 0), due_date: cf.due_date || null } }); setCf({ kind: "COMPULSORY" }); cam.reload(); }); }}>
              <Field label="Title"><input className="form-control" required {...set(cf, setCf, "title")} /></Field>
              <div className="row">
                <div className="col-6">
                  <Field label="Type">
                    <select className="form-select" {...set(cf, setCf, "kind")}>
                      <option value="COMPULSORY">Compulsory (emergency)</option>
                      <option value="VOLUNTARY">Voluntary (birthday)</option>
                    </select>
                  </Field>
                </div>
                {cf.kind === "COMPULSORY" && (
                  <div className="col-6">
                    <Field label="Pledge per member"><input className="form-control" type="number" min="1" required {...set(cf, setCf, "pledge_per_member")} /></Field>
                  </div>
                )}
                <div className="col-6">
                  <Field label="Target (optional)"><input className="form-control" type="number" min="0" {...set(cf, setCf, "target_amount")} /></Field>
                </div>
                {cf.kind === "COMPULSORY" && (
                  <div className="col-6">
                    <Field label="Due date"><input className="form-control" type="date" {...set(cf, setCf, "due_date")} /></Field>
                  </div>
                )}
              </div>
              <button className="btn btn-accent" disabled={busy}>Create campaign</button>
            </form>
          </Card>
        </div>
      </div>
    </>
  );
}

// ---------------------------------------------------------------- Chair & settings
const FLAG_LABELS = {
  can_approve_members: "Approve members",
  can_manage_finances: "Manage finances",
  can_sign_disbursements: "Sign loans",
  can_manage_bylaws: "Manage bylaws and roles",
  can_publish_minutes: "Publish minutes",
};

export function Settings() {
  const { user } = useAuth();
  const [run, { busy, error }] = useAction();
  const [queue, qm] = useLoad("/loans/queue/");
  const [group, gm] = useLoad("/group/");
  const [members, mm] = useLoad("/members/");
  const [audit, am] = useLoad("/audit/");
  const [gf, setGf] = useState(null);
  const [check, setCheck] = useState(null);
  const form = gf || group || {};
  const toSign = queue?.loans.filter((l) => l.status === "PENDING_APPROVAL") || [];
  const sign = (id) => run(async () => { await api(`/loans/${id}/sign/`, { method: "POST" }); qm.reload(); });
  const reject = (id) => run(async () => { await api(`/loans/${id}/reject/`, { method: "POST", body: { reason: window.prompt("Reason?") || "" } }); qm.reload(); });
  const save = (e) => { e.preventDefault(); run(async () => { await api("/group/", { method: "PATCH", body: { ...form, invite_code: undefined } }); setGf(null); gm.reload(); }); };
  const changeRole = (m, patch) => run(async () => {
    const flags = patch.flags || Object.fromEntries(Object.keys(FLAG_LABELS).map((k) => [k, m[k]]));
    await api(`/members/${m.id}/roles/`, { method: "PATCH", body: { role: patch.role || m.role, flags: patch.role ? undefined : flags } }); mm.reload(); am.reload();
  });
  return (
    <>
      <h1 className="h3 mb-3">Chair and group settings</h1>
      <Alert>{error}</Alert>
      {user.can_sign_disbursements && (
        <Card title={`Approval queue (needs ${queue?.required_signatories ?? "-"} signatures)`} className="mb-3">
          {toSign.length ? (
            toSign.map((l) => {
              const own = l.borrower === user.id;
              return (
                <div key={l.id} className="d-flex flex-wrap justify-content-between align-items-center py-2 border-bottom border-secondary-subtle gap-2">
                  <div>
                    <strong>{l.borrower_name}</strong>: {kes(l.principal)}, {l.term_months} months
                    <div className="small text-muted">{l.signatures} of {queue.required_signatories} signatures. {l.purpose}</div>
                  </div>
                  {own ? (
                    <span className="small text-warning">You cannot approve your own loan</span>
                  ) : l.signed_by_me ? (
                    <Badge>APPROVED</Badge>
                  ) : (
                    <div className="d-flex gap-2">
                      <button className="btn btn-accent btn-sm" disabled={busy} onClick={() => sign(l.id)}>Sign and approve</button>
                      <button className="btn btn-quiet btn-sm" disabled={busy} onClick={() => reject(l.id)}>Reject</button>
                    </div>
                  )}
                </div>
              );
            })
          ) : (
            <Empty>No loans waiting for signatures.</Empty>
          )}
        </Card>
      )}
      {user.can_manage_bylaws && (
        <>
          <Card title="Bylaws and rules" className="mb-3">
            <form onSubmit={save} className="row g-3">
              {[["name", "Group name", "text"], ["contribution_amount", "Monthly contribution (KES)", "number"], ["due_day", "Due day (1-28)", "number"], ["penalty_value", "Penalty value", "number"], ["loan_multiplier", "Loan multiplier", "number"], ["loan_interest_percent", "Loan interest %", "number"], ["required_signatories", "Signatures per loan", "number"]].map(([k, l, t]) => (
                <div className="col-md-4" key={k}>
                  <Field label={l}><input className="form-control" type={t} step="any" value={form[k] ?? ""} onChange={(e) => setGf({ ...form, [k]: e.target.value })} /></Field>
                </div>
              ))}
              <div className="col-md-4">
                <Field label="Penalty type">
                  <select className="form-select" value={form.penalty_type || "FIXED"} onChange={(e) => setGf({ ...form, penalty_type: e.target.value })}>
                    <option value="FIXED">Fixed</option>
                    <option value="PERCENT">Percent</option>
                  </select>
                </Field>
              </div>
              <div className="col-12">
                <Field label="Announcement"><textarea className="form-control" rows="2" value={form.announcement || ""} onChange={(e) => setGf({ ...form, announcement: e.target.value })} /></Field>
              </div>
              <div className="col-12">
                <button className="btn btn-accent" disabled={busy || !gf}>Save rules</button>
              </div>
            </form>
          </Card>
          <Card title="Roles and permissions" className="mb-3">
            <p className="small text-muted">Changing a role resets permissions to that role's defaults. You cannot change your own role, and the group must always keep at least one signatory and one rules manager.</p>
            <div className="table-responsive">
              <table className="table table-sm align-middle">
                <thead>
                  <tr>
                    <th>Member</th>
                    <th>Role</th>
                    {Object.values(FLAG_LABELS).map((l) => <th key={l} className="text-center small">{l}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {members?.map((m) => {
                    const me = m.id === user.id;
                    return (
                      <tr key={m.id}>
                        <td>{m.full_name}{me && <span className="small text-muted"> (you)</span>}</td>
                        <td>
                          <select className="form-select form-select-sm" disabled={me || busy} value={m.role} onChange={(e) => changeRole(m, { role: e.target.value })}>
                            {["MEMBER", "TREASURER", "CHAIRPERSON", "SECRETARY"].map((r) => <option key={r}>{r}</option>)}
                          </select>
                        </td>
                        {Object.keys(FLAG_LABELS).map((k) => (
                          <td key={k} className="text-center">
                            <input
                              type="checkbox"
                              className="form-check-input"
                              aria-label={`${FLAG_LABELS[k]} for ${m.full_name}`}
                              disabled={me || busy}
                              checked={m[k]}
                              onChange={(e) => changeRole(m, { flags: { ...Object.fromEntries(Object.keys(FLAG_LABELS).map((x) => [x, m[x]])), [k]: e.target.checked } })}
                            />
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
      <Card title="Audit log" actions={<button className="btn btn-quiet btn-sm" onClick={async () => setCheck(await api("/audit/verify/"))}>Verify chain</button>}>
        {check && <Alert kind={check.ok ? "success" : "danger"}>{check.ok ? "Chain intact: no entry has been altered." : `Chain broken at entry #${check.first_bad_id}.`}</Alert>}
        {audit?.length ? (
          <div className="table-responsive" style={{ maxHeight: 360 }}>
            <table className="table table-sm">
              <thead>
                <tr><th>#</th><th>When</th><th>Who</th><th>Action</th><th>Item</th></tr>
              </thead>
              <tbody>
                {audit.map((a) => (
                  <tr key={a.id}>
                    <td>{a.id}</td>
                    <td>{new Date(a.created_at).toLocaleString("en-KE")}</td>
                    <td>{a.actor_label}</td>
                    <td>{a.action}</td>
                    <td className="text-muted">{a.entity} {a.entity_id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No activity yet.</Empty>
        )}
      </Card>
    </>
  );
}