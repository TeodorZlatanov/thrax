import type { Anomaly, AnomalyState, AnomalySummary } from "./anomaliesApi";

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
