import { Fragment, useState } from "react";

import { NotesButton } from "../notes/NotesButton";
import { AcknowledgeForm } from "./AcknowledgeForm";
import type { Alarm } from "./alarmsApi";
import { type AlarmRow, alarmKey, alarmRows, headerLine } from "./alarmsView";
import type { ActiveAlarms } from "./useAlarms";
import "./Alarms.css";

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

type OpenAlarmProps = {
  row: AlarmRow;
  alarm: Alarm;
  active: ActiveAlarms;
  acknowledging: boolean;
  onAcknowledge: (key: string | null) => void;
};

function OpenAlarm({ row, alarm, active, acknowledging, onAcknowledge }: OpenAlarmProps) {
  const tone = LEVEL_TONE[row.level];
  return (
    <Fragment>
      <tr>
        <td>
          <span className={`chip ${tone}`}>{row.level}</span>
        </td>
        <td className="alarm-parameter">{row.parameter}</td>
        <td className="mono">
          {row.value}
          {row.limit && <span className="muted"> · {row.limit}</span>}
        </td>
        <td className="mono time">
          {row.raised}
          {row.dumped && <span className="dumped"> · in a Dump</span>}
        </td>
        <td className={row.outOfLimits ? "" : "muted"}>
          {row.outOfLimits ? "Out of limits" : "Back in limits"}
        </td>
        <td>
          <span className={row.state === "UNACKNOWLEDGED" ? `chip ${tone}` : "chip"}>
            {row.state}
          </span>
        </td>
        <td className="row-actions">
          {row.state === "UNACKNOWLEDGED" && !acknowledging && (
            <button
              type="button"
              className="button small"
              disabled={active.lost}
              aria-label={`Acknowledge ${row.parameter}`}
              onClick={() => onAcknowledge(row.key)}
            >
              Acknowledge
            </button>
          )}
        </td>
      </tr>
      {acknowledging && (
        <tr className="acknowledge-row">
          <td colSpan={7}>
            <AcknowledgeForm
              alarm={alarm}
              disabled={active.lost}
              onAcknowledged={() => {
                onAcknowledge(null);
                active.refresh();
              }}
              onCancel={() => onAcknowledge(null)}
            />
          </td>
        </tr>
      )}
    </Fragment>
  );
}

/** S9: the alarms that still need the Operator. */
export function Alarms({ active, nowMs }: { active: ActiveAlarms; nowMs: number }) {
  const rows = active.alarms && alarmRows(active.alarms, nowMs);
  const byKey = new Map(active.alarms?.map((alarm) => [alarmKey(alarm), alarm]));
  const [acknowledging, setAcknowledging] = useState<string | null>(null);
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
                <th scope="col">Parameter</th>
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
                      acknowledging={acknowledging === row.key}
                      onAcknowledge={setAcknowledging}
                    />
                  )
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </section>
  );
}
