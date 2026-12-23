import { useState } from "react";

import { isLost, usePoll } from "../polling/usePoll";
import { markHandoverRead, parseUnreadHandover, UNREAD_HANDOVER_URL } from "./handoverApi";
import { handoverCardView } from "./handoverCard";
import "./HandoverCard.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

// A handover is signed once a shift; the card only has to notice one within a minute.
const UNREAD_POLL_MS = 30_000;

type HandoverCardProps = {
  nowMs: number;
  /** Open the Logbook with this handover in its panel. */
  onRead: (id: number) => void;
};

/** S8's handover card: the newest handover, above everything else, until it is marked read. */
export function HandoverCard({ nowMs, onRead }: HandoverCardProps) {
  const [marked, setMarked] = useState(0);
  const poll = usePoll(UNREAD_HANDOVER_URL, UNREAD_POLL_MS, parseUnreadHandover, {
    refreshKey: String(marked),
  });
  const [problem, setProblem] = useState<string | null>(null);
  const handover = poll.latest?.handover ?? null;
  if (handover === null) return null;
  const lost = isLost(poll);
  const view = handoverCardView(handover, nowMs);
  return (
    <section
      className={`surface card handover-card${lost ? " greyed" : ""}`}
      aria-labelledby="handover-card-title"
    >
      <div className="card-head">
        <h3 id="handover-card-title">{view.label}</h3>
        <span className="handover-counts">
          <span className={handover.report.open_alarms.length ? "chip warning" : "chip"}>
            {view.alarms}
          </span>
          <span className={handover.report.open_anomalies.length ? "chip warning" : "chip"}>
            {view.anomalies}
          </span>
        </span>
      </div>
      <p className="handover-card-summary">{view.summary}</p>
      {lost && (
        <p className="handover-retrying" role="status">
          The ops service isn&apos;t responding. Retrying.
        </p>
      )}
      <div className="handover-card-actions">
        <button type="button" className="button" onClick={() => onRead(handover.id)}>
          Read the handover
        </button>
        <OnlyFor role="operator">
          <button
            type="button"
            className="text-link handover-mark-read"
            disabled={lost}
            onClick={() => {
              setProblem(null);
              markHandoverRead(handover.id)
                .then(() => setMarked((count) => count + 1))
                .catch((error: unknown) => setProblem((error as Error).message));
            }}
          >
            Mark read
          </button>
        </OnlyFor>
        {problem && (
          <span className="field-problem" role="alert">
            {problem}
          </span>
        )}
      </div>
      <RoleReason role="operator" />
    </section>
  );
}
