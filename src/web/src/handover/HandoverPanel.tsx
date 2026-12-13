import { useEffect, useId, useRef, useState } from "react";

import type { Alarm } from "../alarms/alarmsApi";
import { anomaliesUrl, parseAnomalies } from "../anomalies/anomaliesApi";
import { NEXT_PASS_QUEUE, parseCommandHistory, YAMCS_API } from "../commanding/commandingApi";
import { logbookUrl, parseLogbook } from "../logbook/logbookApi";
import { LIVE_ADDRESSES, type MissionAddresses } from "../mission/missionAddresses";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, usePoll } from "../polling/usePoll";
import { useYamcsRecord } from "../yamcsFeed/useYamcsRecord";
import { parseScheduleReport, scheduleReportUrl } from "../schedule/scheduleApi";
import { scheduleRows } from "../schedule/scheduleView";
import { parsePassLog, passLogUrl } from "../stations/passLogApi";
import { newestHousekeepingUrl, parseOnboardOffset } from "../telemetry/onboardTime";
import {
  DRAFT_START_URL,
  type Handover,
  type HandoverReport,
  handoverUrl,
  parseDraftStart,
  parseHandover,
  signHandover,
} from "./handoverApi";
import { handoverDraft, reportSections } from "./handoverDraft";
import "../notes/NotesDrawer.css";
import "./HandoverPanel.css";

// The draft is rebuilt on each answer until it is signed.
const DRAFT_POLL_MS = 10_000;
const DAY_MS = 86_400_000;

const parseReport = (body: unknown) => ({ latest: parseScheduleReport(body) });

/** Yamcs's command history from `startMs`, the draft's Commands and the schedule's names. */
function commandsSinceUrl(addresses: MissionAddresses, startMs: number): string {
  const minute = Math.floor(startMs / 60_000) * 60_000;
  const query = new URLSearchParams({ start: new Date(minute).toISOString(), limit: "200" });
  return `${YAMCS_API}/archive/${addresses.yamcsInstance}/commands?${query.toString()}`;
}

/** The report's sections, read-only, as a draft or a signed handover shows them. */
function ReportSections({ report, nowMs }: { report: HandoverReport; nowMs: number }) {
  return (
    <div className="handover-sections">
      {reportSections(report, nowMs).map((section) => (
        <section key={section.title} className="handover-section">
          <h3>
            {section.title} <span className="muted">· {section.lines.length}</span>
          </h3>
          {section.lines.length === 0 ? (
            <p className="muted">None.</p>
          ) : (
            <ul>
              {section.lines.map((line, index) => (
                <li key={index}>{line}</li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}

type DraftProps = {
  nowMs: number;
  alarms: readonly Alarm[] | null;
  onSigned: (handover: Handover) => void;
};

/** The draft since the last handover, rebuilt as it changes, with the summary and Sign handover. */
function Draft({ nowMs, alarms, onSigned }: DraftProps) {
  const addresses = useMissionAddresses();
  const summaryId = useId();
  const start = usePoll(DRAFT_START_URL, DRAFT_POLL_MS, parseDraftStart);
  const fromMs = start.latest?.coversFromMs ?? null;
  // The Onboard Schedule names its entries from the history, so it reads a day back at least.
  const historyFromMs = fromMs === null ? null : Math.min(fromMs, nowMs - DAY_MS);
  const passLog = usePoll(passLogUrl(addresses), DRAFT_POLL_MS, parsePassLog);
  // A handover is signed on the Live Mission only, so its draft reads the Live Mission's
  // Anomalies and notes, never a Scenario run's.
  const anomalies = usePoll(anomaliesUrl(LIVE_ADDRESSES), DRAFT_POLL_MS, parseAnomalies);
  const history = usePoll(
    historyFromMs === null ? null : commandsSinceUrl(addresses, historyFromMs),
    DRAFT_POLL_MS,
    parseCommandHistory,
  );
  const queue = useYamcsRecord(NEXT_PASS_QUEUE);
  const schedule = usePoll(scheduleReportUrl(addresses), DRAFT_POLL_MS, parseReport);
  const offset = usePoll(newestHousekeepingUrl(addresses), DRAFT_POLL_MS, parseOnboardOffset);
  const notes = usePoll(
    fromMs === null
      ? null
      : logbookUrl(LIVE_ADDRESSES, { since: new Date(fromMs).toISOString(), kind: "note" }),
    DRAFT_POLL_MS,
    parseLogbook,
  );
  const [summary, setSummary] = useState("");
  const [signing, setSigning] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const polls = [start, passLog, anomalies, history, schedule, notes];
  const lost = queue.lost || polls.some(isLost);
  const report =
    fromMs !== null &&
    alarms !== null &&
    passLog.latest &&
    anomalies.latest &&
    history.latest &&
    queue.latest &&
    schedule.latest &&
    notes.latest
      ? handoverDraft({
          fromMs,
          toMs: nowMs,
          passLog: passLog.latest,
          alarms,
          anomalies: anomalies.latest,
          history: history.latest,
          queue: queue.latest,
          schedule: scheduleRows(schedule.latest.latest, history.latest, nowMs, offset.latest),
          notes: notes.latest,
        })
      : null;
  if (fromMs === null || report === null) {
    return lost ? (
      <p className="handover-retrying" role="status">
        A service isn&apos;t responding, so the draft can&apos;t be built. Retrying.
      </p>
    ) : (
      <div className="handover-skeleton" aria-busy="true">
        {[0, 1, 2, 3].map((row) => (
          <span key={row} className="skeleton" />
        ))}
      </div>
    );
  }
  return (
    <>
      <p className="handover-covers muted">
        Since {new Date(fromMs).toISOString().slice(0, 16).replace("T", " ")} UTC
      </p>
      <form
        className="handover-summary"
        onSubmit={(event) => {
          event.preventDefault();
          if (summary.trim() === "" || lost) return;
          setSigning(true);
          setProblem(null);
          signHandover(fromMs, nowMs, report, summary.trim())
            .then(onSigned)
            .catch((error: unknown) => setProblem((error as Error).message))
            .finally(() => setSigning(false));
        }}
      >
        <label className="field-label" htmlFor={summaryId}>
          Summary
        </label>
        <textarea
          id={summaryId}
          className="field-input"
          value={summary}
          placeholder="What the next shift needs to know first."
          onChange={(event) => setSummary(event.target.value)}
        />
        <div className="form-buttons">
          <button
            type="submit"
            className="button primary"
            disabled={summary.trim() === "" || signing || lost}
            aria-describedby={summary.trim() === "" ? `${summaryId}-why` : undefined}
          >
            Sign handover
          </button>
          {summary.trim() === "" && (
            <span id={`${summaryId}-why`} className="muted">
              Write a summary first
            </span>
          )}
        </div>
        {lost && (
          <p className="handover-retrying" role="status">
            A service isn&apos;t responding. Retrying.
          </p>
        )}
        {problem && (
          <p className="field-problem" role="alert">
            {problem}
          </p>
        )}
      </form>
      <ReportSections report={report} nowMs={nowMs} />
    </>
  );
}

/** A signed handover, read-only, with its signed time and summary. */
function Signed({ id, nowMs }: { id: number; nowMs: number }) {
  const poll = usePoll(handoverUrl(id), 60_000, parseHandover);
  const handover = poll.latest;
  if (handover === null) {
    return isLost(poll) ? (
      <p className="handover-retrying" role="status">
        The ops service isn&apos;t responding. Retrying.
      </p>
    ) : (
      <div className="handover-skeleton" aria-busy="true">
        {[0, 1, 2].map((row) => (
          <span key={row} className="skeleton" />
        ))}
      </div>
    );
  }
  const time = (iso: string) => new Date(iso).toISOString().slice(0, 16).replace("T", " ");
  return (
    <>
      <p className="handover-covers muted">
        Signed {time(handover.signed_at)} UTC · covers {time(handover.covers_from)} to{" "}
        {time(handover.covers_to)} UTC
      </p>
      <p className="handover-signed-summary">{handover.summary}</p>
      <ReportSections report={handover.report} nowMs={nowMs} />
    </>
  );
}

/** What the panel shows: the draft for Hand over, or a signed handover from the Logbook. */
export type HandoverShown = { kind: "draft" } | { kind: "signed"; id: number };

type HandoverPanelProps = {
  shown: HandoverShown | null;
  nowMs: number;
  /** S9's active alarms, the draft's open alarms; null until Yamcs has answered. */
  alarms: readonly Alarm[] | null;
  onClose: () => void;
  onSigned: (handover: Handover) => void;
};

/**
 * The handover panel on S11: a modal from the right edge, like the notes drawer. The native dialog
 * makes the screen behind it inert, keeps focus inside, and closes on Esc.
 */
export function HandoverPanel({ shown, nowMs, alarms, onClose, onSigned }: HandoverPanelProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (shown && !element.open) element.showModal();
    if (!shown && element.open) element.close();
  }, [shown]);
  return (
    <dialog
      ref={dialog}
      className="notes-drawer handover-drawer"
      aria-labelledby="handover-title"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}
    >
      <div className="notes-panel">
        <header className="notes-head">
          <h2 id="handover-title">{shown?.kind === "signed" ? "Handover" : "Hand over"}</h2>
          <button
            type="button"
            className="icon-button"
            aria-label="Close the handover"
            onClick={() => dialog.current?.close()}
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
        </header>
        <div className="handover-body">
          {shown?.kind === "draft" && <Draft nowMs={nowMs} alarms={alarms} onSigned={onSigned} />}
          {shown?.kind === "signed" && <Signed key={shown.id} id={shown.id} nowMs={nowMs} />}
        </div>
      </div>
    </dialog>
  );
}
