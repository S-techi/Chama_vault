import { useState } from "react";
import { api, download } from "../api";
import { Alert, Badge, Card, Empty, day, useAction, useLoad } from "../ui";

const CHOICES = [
  { key: "YES", label: "Yes" },
  { key: "NO", label: "No" },
  { key: "ABSTAIN", label: "Abstain" },
];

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

export default function Governance() {
  const [polls, pm] = useLoad("/proposals/");
  const [q, setQ] = useState("");
  const [minutes] = useLoad(`/minutes/?q=${encodeURIComponent(q)}`);
  const [run, { busy, error }] = useAction();

  const vote = (id, choice) =>
    run(async () => {
      await api(`/proposals/${id}/vote/`, { method: "POST", body: { choice } });
      await pm.reload();
    });

  const live = polls?.filter((p) => p.is_open) || [];
  const done = polls?.filter((p) => !p.is_open) || [];

  return (
    <>
      <h1 className="h3 mb-3">Votes and minutes</h1>
      <Alert>{error}</Alert>
      <Card title="Open votes" className="mb-3">
        {live.length ? (
          live.map((p) => {
            const tally = p.results || { YES: 0, NO: 0, ABSTAIN: 0 };
            return (
              <div key={p.id} className="mb-3 pb-3 border-bottom border-secondary-subtle">
                <strong>{p.title}</strong>
                <div className="small text-muted">
                  {p.description} Closes {day(p.closes_at)}. One vote per member; you can change your choice until it closes.
                </div>
                <div className="mt-2 small text-muted">
                  Live tally ({p.total_votes ?? 0} {p.total_votes === 1 ? "vote" : "votes"}):{" "}
                  <span className="text-body">
                    Yes {tally.YES} / No {tally.NO} / Abstain {tally.ABSTAIN}
                  </span>
                </div>
                {p.my_vote && (
                  <div className="mt-1 small">
                    Current choice: <Badge>{p.my_vote}</Badge>
                  </div>
                )}
                <div className="d-flex gap-2 mt-2">
                  {CHOICES.map(({ key, label }) => {
                    const selected = p.my_vote === key;
                    return (
                      <button
                        key={key}
                        className={`btn btn-sm ${selected ? "btn-vote-selected" : "btn-quiet"}`}
                        disabled={busy || selected}
                        onClick={() => vote(p.id, key)}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })
        ) : (
          <Empty>No open votes.</Empty>
        )}
      </Card>
      <Card title="Closed votes" className="mb-3">
        {done.length ? (
          done.map((p) => {
            const tally = p.results || { YES: 0, NO: 0, ABSTAIN: 0 };
            const outcome = getOutcome(tally);
            return (
              <div
                key={p.id}
                className="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2 pb-2 border-bottom border-secondary-subtle"
              >
                <div>
                  <strong>{p.title}</strong>
                  <div className="small text-muted">
                    Yes {tally.YES} / No {tally.NO} / Abstain {tally.ABSTAIN}
                  </div>
                </div>
                <span className={`cv-badge ${outcome.tone}`}>{outcome.label}</span>
              </div>
            );
          })
        ) : (
          <Empty>No closed votes yet.</Empty>
        )}
      </Card>
      <Card
        title="Meeting minutes"
        actions={
          <button className="btn btn-quiet btn-sm" onClick={() => download("/statements/me/", "my-statement.csv")}>
            Export my statement
          </button>
        }
      >
        <input
          className="form-control mb-3"
          placeholder="Search minutes"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Search minutes"
        />
        {minutes?.length ? (
          minutes.map((m) => (
            <details key={m.id} className="mb-2">
              <summary>
                {m.title} <span className="text-muted small">{day(m.meeting_date)}</span>{" "}
                {m.status === "DRAFT" && <Badge>DRAFT</Badge>}
              </summary>
              <div className="mt-2 small" style={{ whiteSpace: "pre-wrap" }}>
                <p>
                  <strong>Attendees:</strong> {m.attendees || "-"}
                </p>
                <p>
                  <strong>Agenda and decisions:</strong>
                  {"\n"}
                  {m.agenda_decisions || "-"}
                </p>
                <p>
                  <strong>Action items:</strong>
                  {"\n"}
                  {m.action_items || "-"}
                </p>
              </div>
            </details>
          ))
        ) : (
          <Empty>{q ? "No minutes match your search." : "No minutes published yet."}</Empty>
        )}
      </Card>
    </>
  );
}