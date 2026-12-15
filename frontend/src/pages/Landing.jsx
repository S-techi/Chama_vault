import { Link, Navigate } from "react-router-dom";
import { useAuth } from "../auth";
import { kes, useLoad } from "../ui";

const FEATURES = [
  ["Savings and merry-go-round", "Monthly contributions paid by M-Pesa, late penalties worked out for you, and a payout order everyone can see."],
  ["Guarantor micro-loans", "Members guarantee each other with locked savings. Two officials sign every loan, and nobody signs their own."],
  ["Welfare and birthdays", "Compulsory pledges for emergencies and bereavement. Voluntary giving for birthdays, with no fines."],
  ["Governance and minutes", "One member, one vote. Minutes published by the Secretary. A tamper-evident record of every change."],
];

export default function Landing() {
  const { user } = useAuth();
  const [info, { loading }] = useLoad("/setup/status/");
  if (!loading && info && !info.setup_complete) return <Navigate to="/setup" replace />;
  return (
    <div className="container py-3">
      <nav className="d-flex justify-content-between align-items-center py-2">
        <div className="cv-brand p-0">Chama<span>Vault</span></div>
        {user ? <Link className="btn btn-accent btn-sm" to="/dashboard">Open dashboard</Link> : <Link className="btn btn-quiet btn-sm" to="/login">Sign in</Link>}
      </nav>
      <header className="cv-hero">
        <h1>Your chama, off the spreadsheet.</h1>
        <p className="lead text-muted mt-3" style={{ maxWidth: "52ch" }}>
          {info?.group_name ? `${info.group_name} keeps savings, loans, welfare and votes in one place.` : "Savings, loans, welfare and votes in one place."} No more chat screenshots to prove who paid.
        </p>
        <div className="d-flex gap-2 flex-wrap mt-4">
          <Link className="btn btn-accent btn-lg" to="/login">Sign in</Link>
          <Link className="btn btn-quiet btn-lg" to="/signup">Join with invite code</Link>
        </div>
      </header>
      {info?.setup_complete && (
        <div className="cv-card mb-4">
          <h2>Group rules at a glance</h2>
          <p className="mb-1">Monthly contribution: <strong>{kes(info.contribution_amount)}</strong>, due by day {info.due_day}.</p>
          <p className="mb-1">Loans need {info.required_signatories} official signatures.</p>
          {info.announcement && <p className="mb-0 text-muted">{info.announcement}</p>}
        </div>
      )}
      <div className="row g-3 pb-5">
        {FEATURES.map(([t, d]) => (
          <div className="col-md-6" key={t}><div className="cv-card h-100"><h3>{t}</h3><p className="text-muted mb-0">{d}</p></div></div>
        ))}
      </div>
    </div>
  );
}
