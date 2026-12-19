import type { EntryKind, LogbookEntry } from "./logbookApi";

/** The kind filters S11 offers, in order, with their chip labels. */
export const KIND_FILTERS: readonly { kind: EntryKind; label: string }[] = [
  { kind: "pass", label: "Passes" },
  { kind: "command", label: "Commands" },
  { kind: "alarm", label: "Alarms" },
  { kind: "mode", label: "Modes" },
  { kind: "procedure", label: "Procedures" },
  { kind: "anomaly", label: "Anomalies" },
  { kind: "handover", label: "Handovers" },
  { kind: "note", label: "Notes" },
];

/**
 * Where an entry leads: a station's card on S4, S5 for a Command, S3 plotting a mode, S9 for an
 * alarm, a run's record on S10, an Anomaly on S12, or a handover in S11's panel; null for a note.
 */
export type EntryTarget =
  | { screen: "ground-stations"; stationId: string }
  | { screen: "commanding" }
  | { screen: "alarms" }
  | { screen: "procedures"; runId: number }
  | { screen: "anomalies"; number: number }
  | { screen: "handover"; id: number }
  | { screen: "telemetry"; plot: string }
  | null;

/** One row of the Logbook list. */
export type EntryRow = {
  id: number;
  /** Whose entry it is. */
  mission: string;
  /** UTC, "14:02:11". */
  time: string;
  /** The UTC day it is on, `YYYY-MM-DD`, for opening the Logbook there. */
  day: string;
  kind: EntryKind;
  text: string;
  /** "Corrects the note of 13:58 UTC" on a correction note; null otherwise. */
  correction: string | null;
  target: EntryTarget;
  /** An alarm entry's level colour, from the level its line starts with; null for the rest. */
  tone: "alarm" | "warning" | null;
};

function targetOf(entry: LogbookEntry): EntryTarget {
  if (entry.subject_kind === "station" && entry.subject_id !== null) {
    return { screen: "ground-stations", stationId: entry.subject_id };
  }
  if (entry.subject_kind === "command") return { screen: "commanding" };
  if (entry.subject_kind === "alarm") return { screen: "alarms" };
  if (entry.subject_kind === "handover" && entry.subject_id !== null) {
    const id = Number(entry.subject_id);
    if (Number.isInteger(id)) return { screen: "handover", id };
  }
  if (entry.subject_kind === "anomaly" && entry.subject_id !== null) {
    const number = Number(entry.subject_id);
    if (Number.isInteger(number)) return { screen: "anomalies", number };
  }
  if (entry.subject_kind === "run" && entry.subject_id !== null) {
    const runId = Number(entry.subject_id);
    if (Number.isInteger(runId)) return { screen: "procedures", runId };
  }
  if (entry.subject_kind === "parameter" && entry.subject_id !== null) {
    return { screen: "telemetry", plot: entry.subject_id };
  }
  return null;
}

// The ops service starts every alarm entry with its level: "ALARM raised · BAT_SOC 18.2".
function toneOf(entry: LogbookEntry): EntryRow["tone"] {
  if (entry.kind !== "alarm") return null;
  return entry.text.startsWith("ALARM") ? "alarm" : "warning";
}

const timeOf = (utc: string) => new Date(utc).toISOString().slice(11, 19);

/** The rows for S11's list, in the order given (newest first). */
export function entryRows(entries: readonly LogbookEntry[]): EntryRow[] {
  const byId = new Map(entries.map((entry) => [entry.id, entry]));
  return entries.map((entry) => {
    const corrected =
      entry.corrects_entry_id === null ? undefined : byId.get(entry.corrects_entry_id);
    let correction: string | null = null;
    if (entry.corrects_entry_id !== null) {
      correction = corrected
        ? `Corrects the note of ${timeOf(corrected.at).slice(0, 5)} UTC`
        : "Corrects an earlier note";
    }
    return {
      id: entry.id,
      mission: entry.mission,
      time: timeOf(entry.at),
      day: utcDay(Date.parse(entry.at)),
      kind: entry.kind,
      text: entry.text,
      correction,
      target: targetOf(entry),
      tone: toneOf(entry),
    };
  });
}

/** What Correct puts in the composer: the corrected note's time, to start the correction. */
export function correctionStart(entry: Pick<LogbookEntry, "at">): string {
  return `Correction to the note of ${timeOf(entry.at).slice(0, 5)} UTC: `;
}

/** The UTC day of a time, `YYYY-MM-DD`, as the day picker and the ops service read it. */
export function utcDay(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

/** What S11 says for a day with nothing logged: "Nothing logged on 30 Oct." */
export function emptyDayText(day: string): string {
  const when = new Date(`${day}T00:00:00Z`);
  const month = when.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `Nothing logged on ${when.getUTCDate()} ${month}.`;
}
