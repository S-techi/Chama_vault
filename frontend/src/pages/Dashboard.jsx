import { Link } from "react-router-dom";
import { Badge, Card, Empty, Stat, day, kes, useLoad } from "../ui";
import { useAuth } from "../auth";

export default function Dashboard() {
  const { user } = useAuth();
  const [d, { loading, error }] = useLoad("/dashboard/");
  if (loading) return <p className="text-muted">Loading...</p>;
  if (error) return <p className="text-danger">{error}</p>;
  const c = d.contribution;
  return (
    <>
      <h1 className="h3 mb-3">Hello, {user.full_name.split(" ")[0]}</h1>
      {d.announcement && <div className="cv-card mb-3 text-muted">{d.announcement}</div>}
      <div className="row g-3 mb-3">
        <div className="col-6 col-lg-3"><Card><Stat label="Total savings" value={kes(d.savings.total)} /></Card></div>
        <div className="col-6 col-lg-3"><Card><Stat label="Available savings" value={kes(d.savings.available)} tone="accent" /></Card></div>
        <div className="col-6 col-lg-3"><Card><Stat label="Locked for guarantees" value={kes(d.savings.locked)} tone="locked" /></Card></div>
        <div className="col-6 col-lg-3"><Card><Stat label="Loan balance" value={kes(d.loan.active_balance)} />{d.loan.next_installment && <div className="small text-muted">Next: {kes(d.loan.next_installment.amount)} on {day(d.loan.next_installment.due_date)}</div>}</Card></div>
      </div>
      <div className="row g-3">
        <div className="col-lg-6"><Card title="This month's contribution" actions={!c.paid && <Link className="btn btn-accent btn-sm" to="/savings">Pay via M-Pesa</Link>}>
          <p className="mb-1">{kes(c.amount)} due by {day(c.due_date)} {c.paid ? <Badge>PAID</Badge> : c.overdue ? <Badge>OVERDUE</Badge> : <Badge>PENDING</Badge>}</p>
          {c.overdue && <p className="text-danger mb-0">Late penalty of {kes(c.penalty)} applies.</p>}
        </Card></div>
        <div className="col-lg-6"><Card title="Merry-go-round">
          {d.merry_go_round.my_turn ? <p className="mb-1">Your turn: <strong>{day(d.merry_go_round.my_turn.payout_date)}</strong> ({kes(d.merry_go_round.my_turn.amount)})</p> : <Empty>You have no upcoming turn.</Empty>}
          {d.merry_go_round.next_payout && <p className="small text-muted mb-0">Next payout goes to {d.merry_go_round.next_payout.member_name} on {day(d.merry_go_round.next_payout.payout_date)}.</p>}
        </Card></div>
        <div className="col-lg-6"><Card title="Welfare and events" actions={<Link to="/welfare" className="small">View all</Link>}>
          {d.welfare.length ? d.welfare.map((w) => <div key={w.id} className="d-flex justify-content-between mb-1"><span>{w.title}</span><Badge>{w.kind}</Badge></div>) : <Empty>No open campaigns.</Empty>}
        </Card></div>
        <div className="col-lg-6"><Card title="Votes waiting for you" actions={<Link to="/governance" className="small">Vote</Link>}>
          {d.open_votes.length ? d.open_votes.map((v) => <div key={v.id} className="mb-1">{v.title} <span className="small text-muted">closes {day(v.closes_at)}</span></div>) : <Empty>You are up to date.</Empty>}
        </Card></div>
      </div>
      {d.desk && (
        <Card title="Official desk: pending actions" className="mt-3">
          <div className="d-flex flex-wrap gap-3">
            {"pending_members" in d.desk && <Link to="/admin/secretary" className="btn btn-quiet">Sign-ups to approve: {d.desk.pending_members}</Link>}
            {"loans_to_review" in d.desk && <Link to="/admin/treasurer" className="btn btn-quiet">Loans to review: {d.desk.loans_to_review}</Link>}
            {"pending_payments" in d.desk && <Link to="/admin/treasurer" className="btn btn-quiet">M-Pesa pending: {d.desk.pending_payments}</Link>}
            {"loans_to_sign" in d.desk && <Link to="/admin/settings" className="btn btn-quiet">Loans to sign: {d.desk.loans_to_sign}</Link>}
            {"draft_minutes" in d.desk && <Link to="/admin/secretary" className="btn btn-quiet">Draft minutes: {d.desk.draft_minutes}</Link>}
          </div>
        </Card>
      )}
    </>
  );
}
