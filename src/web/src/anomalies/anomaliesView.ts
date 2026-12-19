import type { Alarm, CrossedLimit, PastAlarm } from "../alarms/alarmsApi";
import { limitText } from "../alarms/alarmsView";
import { parseTimeText } from "../clock/timeText";
import type { LogbookEntry } from "../logbook/logbookApi";
import type { RunSummary } from "../procedures/proceduresApi";
import { type PlotRange, rangeLabel } from "../telemetry/plotRange";
import type {
  Anomaly,
  AnomalyLink,
  AnomalyState,
  AnomalySummary,
  NewLink,
  NewView,
  TelemetryView,
} from "./anomaliesApi";

/** A state chip's colour, as the design brief gives it: OPEN amber, INVESTIGATING blue, CLOSED grey. */
export const STATE_TONES: Record<AnomalyState, "warning" | "info" | ""> = {
  OPEN: "warning",
  INVESTIGATING: "info",
  CLOSED: "",
};

/** An Anomaly's name: "AN-0007". */
export function anomalyName(number: number): string {
  return `AN-${String(number).padStart(4, "0")}`;
}

/** A UTC time, "14:02:11", with its day before it when it isn't `nowMs`'s UTC day. */
export function dayTime(iso: string, nowMs: number): string {
  const at = new Date(iso).toISOString();
  const time = at.slice(11, 19);
  return at.slice(0, 10) === new Date(nowMs).toISOString().slice(0, 10)
    ? time
    : `${at.slice(0, 10)} ${time}`;
}

/** S12's header line: the counts by state, "2 open · 1 investigating · 4 closed". */
export function headerLine(anomalies: readonly AnomalySummary[]): string {
  if (anomalies.length === 0) return "No Anomalies";
  const count = (state: AnomalyState) => anomalies.filter((each) => each.state === state).length;
  return `${count("OPEN")} open · ${count("INVESTIGATING")} investigating · ${count("CLOSED")} closed`;
}

/** One row of S12's list. */
export type AnomalyRow = {
  number: number;
  /** Whose Anomaly it is. */
  mission: string;
  name: string;
  title: string;
  state: AnomalyState;
  tone: "warning" | "info" | "";
  opened: string;
  changed: string;
};

/** The list's rows, in the order the ops service gives them: open and investigating first. */
export function anomalyRows(anomalies: readonly AnomalySummary[], nowMs: number): AnomalyRow[] {
  return anomalies.map((anomaly) => ({
    number: anomaly.number,
    mission: anomaly.mission,
    name: anomalyName(anomaly.number),
    title: anomaly.title,
    state: anomaly.state,
    tone: STATE_TONES[anomaly.state],
    opened: dayTime(anomaly.opened_at, nowMs),
    changed: dayTime(anomaly.changed_at, nowMs),
  }));
}

/** The state changes an Anomaly allows from where it is, as S12's buttons offer them. */
export type StateAction = "investigate" | "close" | "reopen";

/** The buttons an Anomaly's state allows: an open one can be investigated or closed. */
export function stateActions(state: AnomalyState): StateAction[] {
  switch (state) {
    case "OPEN":
      return ["investigate", "close"];
    case "INVESTIGATING":
      return ["close"];
    case "CLOSED":
      return ["reopen"];
  }
}

/** The history as lines, oldest first: "09:00:00 · opened", "09:12:40 · CLOSED · Heater left OFF". */
export function historyLines(anomaly: Anomaly, nowMs: number): string[] {
  return anomaly.changes.map((change, index) => {
    const when = dayTime(change.at, nowMs);
    if (index === 0) return `${when} · opened`;
    if (change.state === "OPEN") return `${when} · reopened`;
    return change.resolution
      ? `${when} · ${change.state} · ${change.resolution}`
      : `${when} · ${change.state}`;
  });
}

/** The time a view form shows for a moment: "2026-10-31 03:10:00", as S5's time fields take it. */
export function timeText(ms: number): string {
  return new Date(ms).toISOString().slice(0, 19).replace("T", " ");
}

/** The view form's problems, by field; empty when the view can be saved. */
export function viewProblems(start: string, end: string): { start?: string; end?: string } {
  const startMs = parseTimeText(start);
  const endMs = parseTimeText(end);
  const problems: { start?: string; end?: string } = {};
  if (startMs === null) problems.start = "Enter a UTC time, such as 2026-10-31 03:10:00";
  if (endMs === null) problems.end = "Enter a UTC time, such as 2026-10-31 04:10:00";
  else if (startMs !== null && endMs <= startMs) problems.end = "End must be after the start";
  return problems;
}

/** A saved view's range as S3 plots it. */
export function viewRange(view: TelemetryView): PlotRange {
  return { startMs: Date.parse(view.start), endMs: Date.parse(view.end) };
}

/** A saved view in one line: "BAT_T · 30 Oct 03:10 to 04:10 UTC". */
export function viewText(view: TelemetryView): string {
  return `${view.parameter} · ${rangeLabel(viewRange(view))}`;
}

/** The screen a linked item opens: S9 for an alarm, S11 on an entry's day, S10 on a run's record. */
export type LinkOpens =
  | { screen: "alarms" }
  | { screen: "logbook"; day: string }
  | { screen: "procedures"; runId: number };

/**
 * Where a link leads. An entry's target is "2026-10-31/812", its UTC day and id, so S11 opens on
 * the right day; null for a target this web didn't write.
 */
export function linkOpens(link: Pick<AnomalyLink, "kind" | "target">): LinkOpens | null {
  switch (link.kind) {
    case "alarm":
      return { screen: "alarms" };
    case "entry": {
      const day = /^(\d{4}-\d{2}-\d{2})\/\d+$/.exec(link.target)?.[1];
      return day ? { screen: "logbook", day } : null;
    }
    case "run": {
      const runId = Number(link.target);
      return Number.isInteger(runId) ? { screen: "procedures", runId } : null;
    }
  }
}

/** One item the Link picker offers. */
export type LinkChoice = NewLink & { atMs: number };

/** What an alarm is about: the parameter and its value, or an event's message. */
function alarmSubject(alarm: {
  kind: "parameter" | "event";
  name: string;
  value: number | string;
}) {
  if (alarm.kind === "event") return String(alarm.value);
  return `${alarm.name.split("/").at(-1)} ${alarm.value}`;
}

/**
 * The alarms the picker offers, open ones and those over in the last 7 days, newest first:
 * "WARN · Command failed: TX_OFF · TIMED OUT · 2026-10-30 14:15:49".
 */
export function alarmChoices(
  alarms: readonly Pick<Alarm | PastAlarm, "kind" | "name" | "level" | "value" | "triggeredAt">[],
  nowMs: number,
): LinkChoice[] {
  const choices = alarms.map((alarm) => ({
    kind: "alarm" as const,
    target: `${alarm.name}@${alarm.triggeredAt}`,
    label: `${alarm.level} · ${alarmSubject(alarm)} · ${dayTime(alarm.triggeredAt, nowMs)}`,
    atMs: Date.parse(alarm.triggeredAt),
  }));
  const unique = new Map(choices.map((choice) => [choice.target, choice]));
  return [...unique.values()].sort((a, b) => b.atMs - a.atMs);
}

/** The Logbook entries the picker offers, as the ops service lists them, newest first. */
export function entryChoices(entries: readonly LogbookEntry[], nowMs: number): LinkChoice[] {
  return entries.map((entry) => ({
    kind: "entry",
    target: `${entry.at.slice(0, 10)}/${entry.id}`,
    label: `${entry.text} · ${dayTime(entry.at, nowMs)}`,
    atMs: Date.parse(entry.at),
  }));
}

/** The runs the picker offers: "Safe mode recovery v1 · COMPLETED · 09:12:40". */
export function runChoices(runs: readonly RunSummary[], nowMs: number): LinkChoice[] {
  return runs.map((run) => ({
    kind: "run",
    target: String(run.id),
    label: `${run.title} v${run.version} · ${run.outcome} · ${dayTime(run.started_at, nowMs)}`,
    atMs: Date.parse(run.started_at),
  }));
}

/** What Open Anomaly starts an Anomaly with: a title, and the alarm or entry it came from. */
export type AnomalyStart = { title: string; links: NewLink[]; views: NewView[] };

// A view opened from an alarm shows the half hour either side of it.
const AROUND_ALARM_MS = 30 * 60_000;

type LinkableAlarm = Pick<Alarm, "kind" | "name" | "level" | "value" | "triggeredAt"> & {
  limit?: CrossedLimit | null;
};

/**
 * An Anomaly opened from an alarm: titled from it ("BAT_SOC below 20 %", or an event's message),
 * the alarm linked, and for a parameter, a view from 30 minutes before the sample to 30 after.
 */
export function anomalyFromAlarm(alarm: LinkableAlarm, nowMs: number): AnomalyStart {
  const [choice] = alarmChoices([alarm], nowMs);
  const link = { kind: choice.kind, target: choice.target, label: choice.label };
  if (alarm.kind === "event") return { title: String(alarm.value), links: [link], views: [] };
  const parameter = alarm.name.split("/").at(-1) ?? alarm.name;
  const atMs = Date.parse(alarm.triggeredAt);
  return {
    title: alarm.limit
      ? `${parameter} ${limitText(alarm.limit, parameter)}`
      : `${parameter} ${alarm.value}`,
    links: [link],
    views: [
      {
        parameter,
        start: new Date(atMs - AROUND_ALARM_MS).toISOString(),
        end: new Date(atMs + AROUND_ALARM_MS).toISOString(),
      },
    ],
  };
}

/** An Anomaly opened from a Logbook entry: titled with its line, and the entry linked. */
export function anomalyFromEntry(entry: LogbookEntry, nowMs: number): AnomalyStart {
  const [choice] = entryChoices([entry], nowMs);
  return {
    title: entry.text,
    links: [{ kind: choice.kind, target: choice.target, label: choice.label }],
    views: [],
  };
}
