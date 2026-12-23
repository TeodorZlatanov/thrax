import { Fragment, useMemo, useState } from "react";

import { anomalyFromAlarm } from "../anomalies/anomaliesView";
import { OpenAnomalyButton } from "../anomalies/OpenAnomalyButton";
import { SpacecraftFilter } from "../mission/SpacecraftFilter";
import { useSpacecraftFilter } from "../mission/useSpacecraftFilter";
import { SpacecraftName } from "../mission/SpacecraftName";
import type { SpacecraftIdentity } from "../mission/fleetApi";
import type { MissionAddresses } from "../mission/missionAddresses";
import { MissionAddressesProvider } from "../mission/MissionAddressesProvider";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { Who } from "../names/Who";
import { NotesButton } from "../notes/NotesButton";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost } from "../polling/usePoll";
import { usePollEach } from "../polling/usePollEach";
import { AcknowledgeForm } from "./AcknowledgeForm";
import { parsePastAlarms, pastAlarmsUrl, shelveAlarm, unshelveAlarm } from "./alarmsApi";
import {
  type AlarmRow,
  alarmKey,
  alarmRows,
  headerLine,
  pastAlarmRows,
  type ShelveChoice,
  shelveChoices,
} from "./alarmsView";
import { type ActiveAlarms, type MissionAlarm, unheardNames } from "./useAlarms";
import "./Alarms.css";
import { shiftRecords } from "../mission/missionAddresses";
import { OnlyFor, RoleReason } from "../session/OnlyFor";
import { useYamcsChanges, whoChangedAlarm, type YamcsChange } from "../yamcsFeed/yamcsChanges";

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
  alarm: MissionAlarm;
  active: ActiveAlarms;
  choices: ShelveChoice[];
  panel: RowPanel;
  onPanel: (panel: RowPanel) => void;
  onOpenParameter: (parameter: string, spacecraft: SpacecraftIdentity) => void;
  onOpenAnomaly: (number: number) => void;
  nowMs: number;
  changes: readonly YamcsChange[];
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
  changes,
}: OpenAlarmProps) {
  const addresses = useMissionAddresses();
  const lost = active.unheard.has(addresses.mission);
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
        <td>
          <SpacecraftName spacecraft={addresses.spacecraft} />
        </td>
        <td className="alarm-parameter">
          {row.plot ? (
            <button
              type="button"
              className="text-link"
              title={`Plot ${row.plot} in Telemetry`}
              onClick={() => row.plot && onOpenParameter(row.plot, addresses.spacecraft)}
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
        <td className={row.outOfLimits ? "now" : "now muted"}>{row.now}</td>
        <td>
          <span className={row.state === "UNACKNOWLEDGED" ? "chip outlined" : "chip"}>
            {row.state}
          </span>
          {row.shelvedUntil && <span className="muted shelved-until"> {row.shelvedUntil}</span>}{" "}
          {row.state === "SHELVED" && <Who by={whoChangedAlarm(changes, "shelve", alarm)} />}
          {row.state === "ACKNOWLEDGED" && (
            <Who by={whoChangedAlarm(changes, "acknowledge", alarm)} />
          )}
        </td>
        <td className="row-actions">
          <OnlyFor role="operator">
            {row.state === "UNACKNOWLEDGED" && opened !== "acknowledge" && (
              <button
                type="button"
                className="button small row-action"
                disabled={lost}
                aria-label={`Acknowledge ${row.subject}`}
                onClick={() => onPanel({ key: row.key, kind: "acknowledge" })}
              >
                Acknowledge
              </button>
            )}
            {row.state === "SHELVED" ? (
              <button
                type="button"
                className="button small row-action"
                disabled={lost}
                aria-label={`Unshelve ${row.subject}`}
                onClick={() => change(unshelveAlarm(addresses, alarm))}
              >
                Unshelve
              </button>
            ) : (
              <button
                type="button"
                className="button small row-action"
                disabled={lost}
                aria-expanded={opened === "shelve"}
                aria-label={`Shelve ${row.subject}`}
                onClick={() =>
                  onPanel(opened === "shelve" ? null : { key: row.key, kind: "shelve" })
                }
              >
                Shelve
              </button>
            )}
            <OpenAnomalyButton
              start={() => anomalyFromAlarm(alarm, nowMs)}
              subject={row.subject}
              disabled={lost}
              onOpened={onOpenAnomaly}
            />
          </OnlyFor>
        </td>
      </tr>
      {opened === "acknowledge" && (
        <tr className="acknowledge-row">
          <td colSpan={8}>
            <OnlyFor role="operator">
              <AcknowledgeForm
                alarm={alarm}
                disabled={lost}
                onAcknowledged={() => onPanel(null)}
                onCancel={() => onPanel(null)}
              />
            </OnlyFor>
          </td>
        </tr>
      )}
      {opened === "shelve" && (
        <tr className="acknowledge-row">
          <td colSpan={8}>
            <OnlyFor role="operator">
              <div className="shelve-choices" role="group" aria-label={`Shelve ${row.subject}`}>
                <span className="muted">Shelve for</span>
                {choices.map((choice) => (
                  <button
                    key={choice.label}
                    type="button"
                    className="button small"
                    disabled={lost || choice.durationMs === null}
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
            </OnlyFor>
          </td>
        </tr>
      )}
      {problem && (
        <tr className="acknowledge-row">
          <td colSpan={8}>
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
  missions,
  nowMs,
  onOpenAnomaly,
  changes,
}: {
  active: ActiveAlarms;
  missions: readonly MissionAddresses[];
  nowMs: number;
  onOpenAnomaly: (number: number) => void;
  changes: readonly YamcsChange[];
}) {
  const open = active.alarms?.map(alarmKey).join(" ");
  const requests = missions.map((each) => ({
    key: each.mission,
    url: pastAlarmsUrl(each, nowMs),
  }));
  const poll = usePollEach(requests, HISTORY_POLL_MS, parsePastAlarms, {
    refreshKey: `${active.lost} ${open}`,
    partial: true,
  });
  const past = poll.latest
    ?.flatMap(({ key, answer }) => {
      const mission = missions.find((each) => each.mission === key);
      return mission ? answer.map((alarm) => ({ alarm, mission })) : [];
    })
    .toSorted((one, other) => other.alarm.triggeredAt.localeCompare(one.alarm.triggeredAt));
  const rows =
    past === undefined
      ? null
      : pastAlarmRows(
          past.map(({ alarm }) => alarm),
          nowMs,
        );
  return (
    <section className="surface card past-alarms" aria-labelledby="past-alarms-title">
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
              <th scope="col">Spacecraft</th>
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
              <tr key={`${past?.[index]?.mission.mission} ${row.key}`}>
                <td>
                  <span className={`chip ${LEVEL_TONE[row.level]}`}>{row.level}</span>
                </td>
                <td>
                  {past?.[index] && <SpacecraftName spacecraft={past[index].mission.spacecraft} />}
                </td>
                <td className="alarm-parameter">{row.subject}</td>
                <td className="mono">{row.value}</td>
                <td className="mono time">
                  {row.raised}
                  {row.dumped && <span className="dumped"> · in a Dump</span>}
                </td>
                <td className="mono time">
                  {row.acknowledged ?? "Not acknowledged"}
                  {past?.[index] && row.acknowledged && (
                    <Who
                      by={whoChangedAlarm(changes, "acknowledge", {
                        ...past[index].alarm,
                        mission: past[index].mission.mission,
                      })}
                    />
                  )}
                </td>
                <td className="mono time">{row.cleared}</td>
                <td className="muted">{row.comment}</td>
                <td className="row-actions">
                  {past?.[index] && (
                    <MissionAddressesProvider addresses={past[index].mission}>
                      <OpenAnomalyButton
                        start={() => anomalyFromAlarm(past[index].alarm, nowMs)}
                        subject={row.subject}
                        disabled={isLost(poll)}
                        onOpened={onOpenAnomaly}
                      />
                    </MissionAddressesProvider>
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
  /** Plot a parameter of a spacecraft on S3, which shows the Active spacecraft. */
  onOpenParameter: (parameter: string, spacecraft: SpacecraftIdentity) => void;
  onOpenAnomaly: (number: number) => void;
};

/** S9: the alarms that still need the Operator, and the ones that ended this week. */
export function Alarms({ active, passes, nowMs, onOpenParameter, onOpenAnomaly }: AlarmsProps) {
  const filter = useSpacecraftFilter(active.missions);
  const missions = useMemo(
    () => active.missions.filter((each) => filter.shows(each.mission)),
    [active.missions, filter],
  );
  const rows =
    active.alarms && alarmRows(active.alarms, nowMs).filter((row) => filter.shows(row.mission));
  const byKey = new Map(active.alarms?.map((alarm) => [alarmKey(alarm), alarm]));
  const unheard = unheardNames(active);
  const [panel, setPanel] = useState<RowPanel>(null);
  const choices = shelveChoices(passes, nowMs);
  const changes = useYamcsChanges(
    shiftRecords(useMissionAddresses()),
    active.alarms?.map((alarm) => `${alarm.acknowledged} ${alarm.shelvedUntil}`).join() ?? "",
  );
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
          <SpacecraftFilter filter={filter} />
          <NotesButton screen="alarms" className="screen-notes-button" />
        </div>
      </header>
      <RoleReason role="operator" />
      {active.lost && (
        <p className="alarms-retrying" role="status">
          Yamcs isn&apos;t responding. Retrying.
        </p>
      )}
      {unheard && (
        <p className="alarms-retrying" role="status">
          Yamcs isn&apos;t answering for {unheard}, so its alarms may be missing. Retrying.
        </p>
      )}
      <section className="surface card open-alarms" aria-labelledby="open-alarms-title">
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
          <p className="empty-state">
            {unheard ? "No alarms from the others." : "No alarms. Every parameter is in limits."}
          </p>
        ) : (
          <table className={active.lost ? "alarms-table greyed" : "alarms-table"}>
            <thead>
              <tr>
                <th scope="col">Level</th>
                <th scope="col">Spacecraft</th>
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
                const raisedBy = missions.find((each) => each.mission === row.mission);
                return (
                  alarm &&
                  raisedBy && (
                    <MissionAddressesProvider key={row.key} addresses={raisedBy}>
                      <OpenAlarm
                        row={row}
                        alarm={alarm}
                        active={active}
                        choices={choices}
                        panel={panel}
                        onPanel={setPanel}
                        onOpenParameter={onOpenParameter}
                        onOpenAnomaly={onOpenAnomaly}
                        nowMs={nowMs}
                        changes={changes}
                      />
                    </MissionAddressesProvider>
                  )
                );
              })}
            </tbody>
          </table>
        )}
      </section>
      <History
        active={active}
        missions={missions}
        nowMs={nowMs}
        onOpenAnomaly={onOpenAnomaly}
        changes={changes}
      />
    </section>
  );
}
