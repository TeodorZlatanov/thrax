import { Fragment, useState } from "react";

import { anomalyFromAlarm } from "../anomalies/anomaliesView";
import { OpenAnomalyButton } from "../anomalies/OpenAnomalyButton";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { NotesButton } from "../notes/NotesButton";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, usePoll } from "../polling/usePoll";
import { AcknowledgeForm } from "./AcknowledgeForm";
import {
  type Alarm,
  parsePastAlarms,
  pastAlarmsUrl,
  shelveAlarm,
  unshelveAlarm,
} from "./alarmsApi";
import {
  type AlarmRow,
  alarmKey,
  alarmRows,
  headerLine,
  pastAlarmRows,
  type ShelveChoice,
  shelveChoices,
} from "./alarmsView";
import type { ActiveAlarms } from "./useAlarms";
import "./Alarms.css";

// The history gains an alarm only when one ends, and is read again then, or when Yamcs is back.
const HISTORY_POLL_MS = 300_000;

/** Lucide siren: the rail's icon for this screen, and the Logbook's for alarm entries. */
export function SirenIcon() {
  return (
    <>
      <path d="M7 18v-6a5 5 0 1 1 10 0v6" />
      <path d="M5 21a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-1a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2z" />
      <path d="M21 12h1" />
      <path d="M18.5 4.5 18 5" />
      <path d="M2 12h1" />
      <path d="M12 2v1" />
      <path d="m4.929 4.929.707.707" />
      <path d="M12 12v6" />
    </>
  );
}

const LEVEL_TONE = { WARN: "warning", ALARM: "alarm" } as const;

/** What opens under a row: the acknowledge comment, or the shelve choices. */
type RowPanel = { key: string; kind: "acknowledge" | "shelve" } | null;

type OpenAlarmProps = {
  row: AlarmRow;
  alarm: Alarm;
  active: ActiveAlarms;
  choices: ShelveChoice[];
  panel: RowPanel;
  onPanel: (panel: RowPanel) => void;
  onOpenParameter: (parameter: string) => void;
  onOpenAnomaly: (number: number) => void;
  nowMs: number;
};

function OpenAlarm({
  row,
  alarm,
  active,
  choices,
  panel,
  onPanel,
  onOpenParameter,
  onOpenAnomaly,
  nowMs,
}: OpenAlarmProps) {
  const addresses = useMissionAddresses();
  const tone = LEVEL_TONE[row.level];
  const [problem, setProblem] = useState<string | null>(null);
  const opened = panel?.key === row.key ? panel.kind : null;
  const change = (action: Promise<void>) => {
    setProblem(null);
    action
      .then(() => onPanel(null))
      .catch((error: unknown) => setProblem((error as Error).message));
  };

  return (
    <Fragment>
      <tr className={row.state === "SHELVED" ? "shelved" : undefined}>
        <td>
          <span className={`chip ${tone}`}>{row.level}</span>
        </td>
        <td className="alarm-parameter">
          {row.plot ? (
            <button
              type="button"
              className="text-link"
              title={`Plot ${row.plot} in Telemetry`}
              onClick={() => row.plot && onOpenParameter(row.plot)}
            >
              {row.subject}
            </button>
          ) : (
            row.subject
          )}
        </td>
        <td className="mono">
          {row.value}
          {row.limit && <span className="muted"> · {row.limit}</span>}
        </td>
        <td className="mono time">
          {row.raised}
          {row.dumped && <span className="dumped"> · in a Dump</span>}
        </td>
        <td className={row.outOfLimits ? "" : "muted"}>{row.now}</td>
        <td>
          <span className={row.state === "UNACKNOWLEDGED" ? `chip ${tone}` : "chip"}>
            {row.state}
          </span>
          {row.shelvedUntil && <span className="muted shelved-until"> {row.shelvedUntil}</span>}
        </td>
        <td className="row-actions">
          {row.state === "UNACKNOWLEDGED" && opened !== "acknowledge" && (
            <button
              type="button"
              className="button small"
              disabled={active.lost}
              aria-label={`Acknowledge ${row.subject}`}
              onClick={() => onPanel({ key: row.key, kind: "acknowledge" })}
            >
              Acknowledge
            </button>
          )}
          {row.state === "SHELVED" ? (
            <button
              type="button"
              className="button small"
              disabled={active.lost}
              aria-label={`Unshelve ${row.subject}`}
              onClick={() => change(unshelveAlarm(addresses, alarm))}
            >
              Unshelve
            </button>
          ) : (
            <button
              type="button"
              className="button small"
              disabled={active.lost}
              aria-expanded={opened === "shelve"}
              aria-label={`Shelve ${row.subject}`}
              onClick={() => onPanel(opened === "shelve" ? null : { key: row.key, kind: "shelve" })}
            >
              Shelve
            </button>
          )}
          <OpenAnomalyButton
            start={() => anomalyFromAlarm(alarm, nowMs)}
            subject={row.subject}
            disabled={active.lost}
            onOpened={onOpenAnomaly}
          />
        </td>
      </tr>
      {opened === "acknowledge" && (
        <tr className="acknowledge-row">
          <td colSpan={7}>
            <AcknowledgeForm
              alarm={alarm}
              disabled={active.lost}
              onAcknowledged={() => onPanel(null)}
              onCancel={() => onPanel(null)}
            />
          </td>
        </tr>
      )}
      {opened === "shelve" && (
        <tr className="acknowledge-row">
          <td colSpan={7}>
            <div className="shelve-choices" role="group" aria-label={`Shelve ${row.subject}`}>
              <span className="muted">Shelve for</span>
              {choices.map((choice) => (
                <button
                  key={choice.label}
                  type="button"
                  className="button small"
                  disabled={active.lost || choice.durationMs === null}
                  title={choice.durationMs === null ? "No Pass predicted yet" : undefined}
                  onClick={() =>
                    choice.durationMs !== null &&
                    change(shelveAlarm(addresses, alarm, choice.durationMs))
                  }
                >
                  {choice.label}
                </button>
              ))}
              <button type="button" className="button small" onClick={() => onPanel(null)}>
                Cancel
              </button>
            </div>
          </td>
        </tr>
      )}
      {problem && (
        <tr className="acknowledge-row">
          <td colSpan={7}>
            <p className="acknowledge-problem" role="alert">
              {problem}
            </p>
          </td>
        </tr>
      )}
    </Fragment>
  );
}

function History({
  active,
  nowMs,
  onOpenAnomaly,
}: {
  active: ActiveAlarms;
  nowMs: number;
  onOpenAnomaly: (number: number) => void;
}) {
  const addresses = useMissionAddresses();
  const open = active.alarms?.map(alarmKey).join(" ");
  const poll = usePoll(pastAlarmsUrl(addresses, nowMs), HISTORY_POLL_MS, parsePastAlarms, {
    refreshKey: `${active.lost} ${open}`,
  });
  const past = poll.latest;
  const rows = past && pastAlarmRows(past, nowMs);
  return (
    <section className="glass card past-alarms" aria-labelledby="past-alarms-title">
      <div className="card-head">
        <h3 id="past-alarms-title">History</h3>
        <span className="muted alarms-span">Last 7 days</span>
      </div>
      {rows === null ? (
        <div className="alarms-skeleton" aria-busy="true">
          {[0, 1].map((row) => (
            <span key={row} className="skeleton" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <p className="empty-state">No alarms have ended in the last 7 days.</p>
      ) : (
        <table className={isLost(poll) ? "alarms-table greyed" : "alarms-table"}>
          <thead>
            <tr>
              <th scope="col">Level</th>
              <th scope="col">Parameter or event</th>
              <th scope="col">Value</th>
              <th scope="col">Raised (UTC)</th>
              <th scope="col">Acknowledged</th>
              <th scope="col">Cleared</th>
              <th scope="col">Comment</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.key}>
                <td>
                  <span className={`chip ${LEVEL_TONE[row.level]}`}>{row.level}</span>
                </td>
                <td className="alarm-parameter">{row.subject}</td>
                <td className="mono">{row.value}</td>
                <td className="mono time">
                  {row.raised}
                  {row.dumped && <span className="dumped"> · in a Dump</span>}
                </td>
                <td className="mono time">{row.acknowledged ?? "Not acknowledged"}</td>
                <td className="mono time">{row.cleared}</td>
                <td className="muted">{row.comment}</td>
                <td className="row-actions">
                  {past?.[index] && (
                    <OpenAnomalyButton
                      start={() => anomalyFromAlarm(past[index], nowMs)}
                      subject={row.subject}
                      disabled={isLost(poll)}
                      onOpened={onOpenAnomaly}
                    />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

type AlarmsProps = {
  active: ActiveAlarms;
  passes: PassesAnswer | null;
  nowMs: number;
  onOpenParameter: (parameter: string) => void;
  onOpenAnomaly: (number: number) => void;
};

/** S9: the alarms that still need the Operator, and the ones that ended this week. */
export function Alarms({ active, passes, nowMs, onOpenParameter, onOpenAnomaly }: AlarmsProps) {
  const rows = active.alarms && alarmRows(active.alarms, nowMs);
  const byKey = new Map(active.alarms?.map((alarm) => [alarmKey(alarm), alarm]));
  const [panel, setPanel] = useState<RowPanel>(null);
  const choices = shelveChoices(passes, nowMs);
  return (
    <section className="screen alarms" aria-labelledby="alarms-title">
      <header className="screen-head">
        <div>
          <h1 id="alarms-title">Alarms</h1>
          <p className="screen-line">
            {active.alarms ? headerLine(active.alarms) : "Reading Yamcs's alarms"}
          </p>
        </div>
        <div className="actions">
          <NotesButton screen="alarms" className="screen-notes-button" />
        </div>
      </header>
      {active.lost && (
        <p className="alarms-retrying" role="status">
          Yamcs isn&apos;t responding. Retrying.
        </p>
      )}
      <section className="glass card open-alarms" aria-labelledby="open-alarms-title">
        <div className="card-head">
          <h3 id="open-alarms-title">Open alarms</h3>
        </div>
        {rows === null ? (
          <div className="alarms-skeleton" aria-busy="true">
            {[0, 1, 2].map((row) => (
              <span key={row} className="skeleton" />
            ))}
          </div>
        ) : rows.length === 0 ? (
          <p className="empty-state">No alarms. Every parameter is in limits.</p>
        ) : (
          <table className={active.lost ? "alarms-table greyed" : "alarms-table"}>
            <thead>
              <tr>
                <th scope="col">Level</th>
                <th scope="col">Parameter or event</th>
                <th scope="col">Value and limit</th>
                <th scope="col">Raised (UTC)</th>
                <th scope="col">Now</th>
                <th scope="col">State</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const alarm = byKey.get(row.key);
                return (
                  alarm && (
                    <OpenAlarm
                      key={row.key}
                      row={row}
                      alarm={alarm}
                      active={active}
                      choices={choices}
                      panel={panel}
                      onPanel={setPanel}
                      onOpenParameter={onOpenParameter}
                      onOpenAnomaly={onOpenAnomaly}
                      nowMs={nowMs}
                    />
                  )
                );
              })}
            </tbody>
          </table>
        )}
      </section>
      <History active={active} nowMs={nowMs} onOpenAnomaly={onOpenAnomaly} />
    </section>
  );
}
