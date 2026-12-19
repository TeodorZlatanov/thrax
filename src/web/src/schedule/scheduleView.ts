import { parseTimeText } from "../clock/timeText";
import type { HistoryEntry } from "../commanding/commandingApi";
import {
  type CommandingContactView,
  formatOnboardTime,
  formatRunTime,
  historyRow,
  issuedInLastDay,
} from "../commanding/commandingView";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import { usablePasses } from "../passes/passGreying";
import type { PassesAnswer } from "../passes/passesApi";
import type { LastPass } from "../telemetry/contactApi";
import { type OnboardOffset, utcFromOnboard } from "../telemetry/onboardTime";
import type { ScheduleReport } from "./scheduleApi";

/** One row of the entries table. */
export type ScheduleRow = {
  key: string;
  /** When it runs in UTC, from its onboard time and the offset last measured. */
  runAtMs: number;
  /** "18:00:00 UTC" today, "2026-10-30 18:00:00 UTC" on another day. */
  runAt: string;
  /** The onboard time it is stored for, which BALKAN-2-SIM runs it by: "18:00:01.3 onboard". */
  onboard: string;
  command: string;
  /** "mode=SAFE", or empty. */
  arguments: string;
  /** Sent since the latest list report, which doesn't include it yet. */
  unconfirmed: boolean;
  /** TX ON or TX OFF: half of a Transmit window. */
  transmitter: boolean;
  /** The entry's Command, by APID and sequence count, as the delete Command names it. */
  apid: number;
  sequenceCount: number;
};

// Every Command BALKAN-2-SIM takes is on its one application, APID 100.
const COMMAND_APID = 100;

// A list report gives release times to 1/65536 s and Yamcs's history to the millisecond.
const SAME_TIME_MS = 1;

type TimeTagged = {
  entry: HistoryEntry;
  /** The onboard time it was sent to run at. */
  runAtMs: number;
  sequenceCount: number;
  sentMs: number | null;
};

function timeTagged(history: readonly HistoryEntry[]): TimeTagged[] {
  return history.flatMap((entry) => {
    const runAt = entry.attributes.pus11ScheduleAt;
    const sequenceCount = entry.attributes["ccsds-seqcount"];
    const sent = entry.attributes.Acknowledge_Sent_Time;
    if (typeof runAt !== "number" || typeof sequenceCount !== "number") return [];
    return [
      {
        entry,
        runAtMs: runAt,
        sequenceCount,
        sentMs:
          entry.attributes.Acknowledge_Sent_Status === "OK" && typeof sent === "number"
            ? sent
            : null,
      },
    ];
  });
}

function isTransmitterCommand(name: string | undefined): boolean {
  return name === "TX_ON" || name === "TX_OFF";
}

function argumentsOf(entry: HistoryEntry): string {
  return entry.arguments.map((argument) => `${argument.name}=${argument.value}`).join(" ");
}

/**
 * The entries table: the latest list report's entries, named from the command history, and the
 * time-tagged Commands sent since that report, marked unconfirmed. Both carry onboard times, so
 * they match each other as they are; each row's UTC comes from the offset last measured. An entry
 * whose time has passed has run or been skipped onboard, so it leaves the table, as it leaves the
 * Onboard Schedule.
 */
export function scheduleRows(
  report: ScheduleReport | null,
  commands: readonly HistoryEntry[],
  nowMs: number,
  offset: OnboardOffset | null,
): ScheduleRow[] {
  // Sequence counts come round again, so an older delete could be about another entry.
  const history = issuedInLastDay(commands, nowMs);
  const times = (onboardMs: number) => {
    const runAtMs = utcFromOnboard(onboardMs, offset);
    return {
      runAtMs,
      runAt: formatRunTime(runAtMs, nowMs),
      onboard: formatOnboardTime(onboardMs, nowMs),
    };
  };
  const tagged = timeTagged(history);
  const named = (sequenceCount: number, runAtMs: number) =>
    tagged.find(
      (candidate) =>
        candidate.sequenceCount === sequenceCount &&
        Math.abs(candidate.runAtMs - runAtMs) <= SAME_TIME_MS,
    );
  const reported = (report?.entries ?? []).map((reportedEntry) => {
    const found = named(reportedEntry.sequenceCount, reportedEntry.runAtMs);
    return {
      key: `reported-${reportedEntry.apid}-${reportedEntry.sequenceCount}-${reportedEntry.runAtMs}`,
      ...times(reportedEntry.runAtMs),
      command: found?.entry.name ?? `Command ${reportedEntry.apid}/${reportedEntry.sequenceCount}`,
      arguments: found ? argumentsOf(found.entry) : "",
      unconfirmed: false,
      transmitter: isTransmitterCommand(found?.entry.name),
      apid: reportedEntry.apid,
      sequenceCount: reportedEntry.sequenceCount,
    };
  });
  const inReport = (candidate: TimeTagged) =>
    (report?.entries ?? []).some(
      (reportedEntry) =>
        reportedEntry.sequenceCount === candidate.sequenceCount &&
        Math.abs(reportedEntry.runAtMs - candidate.runAtMs) <= SAME_TIME_MS,
    );
  const sentSince = tagged
    .filter(
      (candidate) =>
        candidate.sentMs !== null &&
        (report === null || candidate.sentMs > report.generationMs) &&
        !inReport(candidate) &&
        !["FAILED", "REMOVED"].includes(historyRow(candidate.entry).stage),
    )
    .map((candidate) => ({
      key: candidate.entry.id,
      ...times(candidate.runAtMs),
      command: candidate.entry.name,
      arguments: argumentsOf(candidate.entry),
      unconfirmed: true,
      transmitter: isTransmitterCommand(candidate.entry.name),
      apid: COMMAND_APID,
      sequenceCount: candidate.sequenceCount,
    }));
  const deleted = deletedEntries(history);
  return [...reported, ...sentSince]
    .filter((row) => row.runAtMs > nowMs && !deleted.has(`${row.apid}/${row.sequenceCount}`))
    .toSorted((first, second) => first.runAtMs - second.runAtMs);
}

// The entries a completed SCHEDULE_DELETE took out, as "APID/sequence count": BALKAN-2-SIM has
// confirmed them gone, so they leave the table before the next list report.
function deletedEntries(history: readonly HistoryEntry[]): Set<string> {
  return new Set(
    history.flatMap((entry) => {
      if (entry.name !== "SCHEDULE_DELETE" || historyRow(entry).stage !== "COMPLETED") return [];
      const value = (name: string) =>
        entry.arguments.find((argument) => argument.name === name)?.value;
      return [`${value("entry_apid")}/${value("entry_sequence_count")}`];
    }),
  );
}

/** The station whose Pass held `ms`, from the passes predicted and each station's last Pass. */
export function stationAt(
  ms: number,
  passes: PassesAnswer | null,
  lastPasses: readonly LastPass[],
  stations: readonly GroundStation[],
): string | null {
  const predicted = passes?.kind === "passes" ? passes.passes : [];
  const pass = predicted.find(
    (candidate) => Date.parse(candidate.aos) <= ms && ms <= Date.parse(candidate.los),
  );
  // A Pass that has ended is no longer predicted; a station's last one ended at its LOS, and no
  // Pass lasts longer than about 15 minutes.
  const last = lastPasses.find((candidate) => {
    const los = Date.parse(candidate.los);
    return ms <= los && los - ms <= 15 * 60_000;
  });
  const id = pass?.station_id ?? last?.station_id;
  if (!id) return null;
  return (stations.find((station) => station.id === id)?.name ?? id).toUpperCase();
}

/** The line under the title: "Reported 14:32:07 UTC via PLANA · 4 entries". */
export function reportLine(report: ScheduleReport, station: string | null): string {
  const time = new Date(report.generationMs).toISOString().slice(11, 19);
  const count = report.entries.length;
  const via = station ? ` via ${station}` : "";
  return `Reported ${time} UTC${via} · ${count} ${count === 1 ? "entry" : "entries"}`;
}

/** What the table says instead of rows, or above them while no list has come down. */
export function scheduleNotice(
  report: ScheduleReport | null,
  rows: readonly ScheduleRow[],
  contact: CommandingContactView,
): string | null {
  if (report === null) {
    const when = contact.nextUplink
      ? `during the next pass: ${contact.nextUplink}.`
      : contact.sendBlocked === null
        ? "now, during this pass."
        : "during the next pass.";
    return `No list from the spacecraft yet. Request one ${when}`;
  }
  if (rows.length === 0)
    return "The Onboard Schedule is empty. Add an entry to time-tag a Command.";
  return null;
}

/** The next whole hour after `nowMs`, as the time field's example: "2026-10-29 18:00:00". */
export function runTimeExample(nowMs: number): string {
  const hour = Math.floor(nowMs / 3_600_000) * 3_600_000 + 3_600_000;
  return new Date(hour).toISOString().slice(0, 19).replace("T", " ");
}

/** What is wrong with a run time, as the line under the field says it; null if nothing. */
export function runTimeProblem(text: string, nowMs: number): string | null {
  const ms = parseTimeText(text);
  return ms !== null && ms > nowMs
    ? null
    : `Enter a time after now, as ${runTimeExample(nowMs)} UTC`;
}

/** The schedule's state as S6 shows it: the chip, the amber line above the table, and the button. */
export type ScheduleStateView = {
  chip: "ENABLED" | "DISABLED" | "SUSPENDED";
  tone: "nominal" | "neutral" | "warning";
  /** Why entries aren't running, while SUSPENDED. */
  line: string | null;
  /** The button beside the chip; null in safe mode, where enabling is refused. */
  action: "enable" | "disable" | null;
};

/**
 * Decide the chip from Housekeeping's SCHEDULE_STATE and OBC_MODE; null until Yamcs has a value.
 * SUSPENDED starts with safe mode and lasts, back in NOMINAL, until a Command enables it.
 */
export function scheduleStateView(
  state: string | undefined,
  mode: string | undefined,
): ScheduleStateView | null {
  switch (state) {
    case "ENABLED":
      return { chip: "ENABLED", tone: "nominal", line: null, action: "disable" };
    case "DISABLED":
      return { chip: "DISABLED", tone: "neutral", line: null, action: "enable" };
    case "SUSPENDED":
      return mode === "SAFE"
        ? {
            chip: "SUSPENDED",
            tone: "warning",
            line: "Suspended: the spacecraft is in safe mode. Entries that fall due are skipped.",
            action: null,
          }
        : {
            chip: "SUSPENDED",
            tone: "warning",
            line: "Suspended since safe mode. Enable the schedule to run entries again.",
            action: "enable",
          };
    default:
      return null;
  }
}

/** The confirmation "Disable schedule" asks for (S6). */
export const DISABLE_CONFIRMATION = {
  title: "Disable the Onboard Schedule?",
  body: "No entry runs until a Command enables it again.",
  confirm: "Disable Onboard Schedule",
};

/** A Transmit window's default margins: TX ON this long before AOS, TX OFF this long after LOS. */
export const DEFAULT_MARGIN_MINUTES = 5;
const MAX_MARGIN_MINUTES = 30;

/** What is wrong with a margin, as the line under its field says it; null if nothing. */
export function marginProblem(text: string): string | null {
  const minutes = Number(text.trim());
  return text.trim() !== "" &&
    Number.isInteger(minutes) &&
    minutes >= 0 &&
    minutes <= MAX_MARGIN_MINUTES
    ? null
    : `Enter whole minutes from 0 to ${MAX_MARGIN_MINUTES}`;
}

/** A Pass the Transmit window form offers. */
export type WindowPass = { id: string; aosMs: number; losMs: number; label: string };

function clock(ms: number): string {
  return new Date(ms).toISOString().slice(11, 16);
}

/**
 * The passes of the next 24 hours not yet over, soonest first, at any station: a Transmit window
 * is for the downlink, so a station that can't transmit counts too. "PLANA 14:32 to 14:41 UTC".
 */
export function windowPasses(
  passes: PassesAnswer | null,
  stations: readonly GroundStation[],
  nowMs: number,
): WindowPass[] {
  const listed = passes?.kind === "passes" ? passes.passes : [];
  const names = new Map(stations.map((station) => [station.id, station.name.toUpperCase()]));
  return usablePasses(listed, { emulatorLost: false })
    .map((pass) => ({
      id: pass.id,
      aosMs: Date.parse(pass.aos),
      losMs: Date.parse(pass.los),
      name: names.get(pass.station_id) ?? pass.station_id.toUpperCase(),
    }))
    .filter((pass) => pass.losMs > nowMs && pass.aosMs < nowMs + 24 * 60 * 60 * 1000)
    .toSorted((first, second) => first.aosMs - second.aosMs)
    .map(({ id, aosMs, losMs, name }) => ({
      id,
      aosMs,
      losMs,
      label: `${name} ${clock(aosMs)} to ${clock(losMs)} UTC`,
    }));
}

/** The two entries a Transmit window stores, and why it can't be added yet, if it can't. */
export type TransmitWindow = { onAtMs: number; offAtMs: number; problem: string | null };

/** TX ON `onMinutes` before the Pass's AOS and TX OFF `offMinutes` after its LOS. */
export function transmitWindow(
  pass: WindowPass,
  onMinutes: number,
  offMinutes: number,
  nowMs: number,
): TransmitWindow {
  const onAtMs = pass.aosMs - onMinutes * 60_000;
  const offAtMs = pass.losMs + offMinutes * 60_000;
  return {
    onAtMs,
    offAtMs,
    problem:
      onAtMs > nowMs
        ? null
        : `This Pass starts too soon to switch on ${onMinutes} min before AOS. Choose a later Pass.`,
  };
}
