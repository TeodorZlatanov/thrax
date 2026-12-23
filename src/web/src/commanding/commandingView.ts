import type { MadeBy } from "../names/madeBy";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import { usablePasses } from "../passes/passGreying";
import type { PassesAnswer } from "../passes/passesApi";
import { formatCountdown, nextPass } from "../passes/passTimes";
import type { Contact } from "../telemetry/contactApi";
import type { HistoryEntry, QueuedCommand, VerificationReport } from "./commandingApi";

/** The Acceptance and Completion verifiers' windows, in the XTCE database. */
export const ACCEPTANCE_WINDOW_S = 10;
export const COMPLETION_WINDOW_S = 30;

/** The header's contact line and whether Send may release a Command now. */
export type CommandingContactView = {
  line: string;
  /** The line is a problem, not a fact: amber. */
  warning: boolean;
  /** Null when Send may release a Command; otherwise why it can't, as the line under Send says. */
  sendBlocked: string | null;
  /** The pass the next-pass queue waits for, "PLANA 14:32 UTC", or the uplink station in contact. */
  target: string | null;
  /** Outside contact, the next uplink pass and how soon: "PLANA in 1:23:45". */
  nextUplink: string | null;
};

/** The inputs to `commandingContactView`, as the app's polls hold them. */
export type CommandingContactInputs = {
  contact: Contact | null;
  contactLost: boolean;
  yamcsLost: boolean;
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  nowMs: number;
};

const EMULATOR_LOST = "Uplink unknown: the Ground Station Emulator isn't responding. Retrying.";
const YAMCS_LOST = "Commanding paused: Yamcs isn't responding. Retrying.";

function formatUtcMinute(ms: number): string {
  return `${new Date(ms).toISOString().slice(11, 16)} UTC`;
}

/** Decide the contact line, counting only stations that can transmit, and whether Send works. */
export function commandingContactView(inputs: CommandingContactInputs): CommandingContactView {
  const { contact, contactLost, yamcsLost, passes, stations, nowMs } = inputs;
  if (contactLost) {
    return {
      line: EMULATOR_LOST,
      warning: true,
      sendBlocked: EMULATOR_LOST,
      target: null,
      nextUplink: null,
    };
  }
  if (contact === null) {
    return {
      line: "Checking the uplink",
      warning: false,
      sendBlocked: "Checking the uplink.",
      target: null,
      nextUplink: null,
    };
  }
  const names = new Map(stations.map((station) => [station.id, station.name.toUpperCase()]));
  const listed = passes?.kind === "passes" ? passes.passes : [];
  if (contact.uplink_station !== null) {
    const name = names.get(contact.uplink_station) ?? contact.uplink_station.toUpperCase();
    const pass = listed.find(
      (candidate) =>
        candidate.station_id === contact.uplink_station &&
        Date.parse(candidate.aos) <= nowMs &&
        Date.parse(candidate.los) > nowMs,
    );
    const los = pass ? ` · LOS in ${formatCountdown(Date.parse(pass.los) - nowMs)}` : "";
    return {
      line: `Uplink via ${name}${los}`,
      warning: false,
      sendBlocked: yamcsLost ? YAMCS_LOST : null,
      target: `${name}, in contact`,
      nextUplink: null,
    };
  }
  const transmitting = new Set(
    stations.filter((station) => station.uhf_transmit !== null).map((station) => station.id),
  );
  const next = nextPass(usablePasses(listed, { emulatorLost: false }), nowMs, (id) =>
    transmitting.has(id),
  );
  if (passes?.kind !== "passes") {
    return {
      line: "No uplink station in contact",
      warning: false,
      sendBlocked: "No uplink station in contact.",
      target: null,
      nextUplink: null,
    };
  }
  if (!next) {
    return {
      line: "No uplink pass in the next 24 hours",
      warning: false,
      sendBlocked: "No uplink station in contact. No uplink pass in the next 24 hours.",
      target: null,
      nextUplink: null,
    };
  }
  const name = names.get(next.station_id) ?? next.station_id.toUpperCase();
  const aosMs = Date.parse(next.aos);
  const countdown = formatCountdown(aosMs - nowMs);
  return {
    line: `No uplink station in contact · next AOS ${name} in ${countdown}`,
    warning: false,
    sendBlocked: `No uplink station in contact. Next AOS: ${name} ${formatUtcMinute(aosMs)} (in ${countdown}).`,
    target: `${name} ${formatUtcMinute(aosMs)}`,
    nextUplink: `${name} in ${countdown}`,
  };
}

/** A Command's stage on its way, as the history's chip names it. */
export type CommandStage =
  | "QUEUED"
  | "SENT"
  | "ACCEPTED"
  | "COMPLETED"
  | "FAILED"
  | "TIMED OUT"
  | "REMOVED";

/** How long a Command may sit queued, unreleased and missing from the queue, before it counts as
 * lost to a Yamcs restart: longer than the two can disagree while a release is in flight. */
export const LOST_TO_RESTART_AFTER_MS = 5000;

/** What the history knows of the next-pass queue: the held Commands' ids, null until it answers. */
export type HeldIds = ReadonlySet<string> | null;

/** One step of a Command's way, for the expanded row. */
export type StageStep = { name: string; status: string; time: string | null };

/** One row of the command history. */
export type HistoryRow = {
  id: string;
  command: string;
  /** "mode=SAFE", or empty for a Command without arguments. */
  arguments: string;
  /** The same arguments by name, as Send again fills the form with them. */
  values: Record<string, string>;
  /** The time it was sent, "14:32:07", or when it was queued until then. */
  sentAt: string;
  sentMs: number;
  stage: CommandStage;
  /** The message of the last report, or why the Command didn't complete. */
  message: string;
  sequenceCount: number | null;
  steps: StageStep[];
  /** When a time-tagged Command runs onboard; null for one that ran when it arrived. */
  runAtMs: number | null;
  /**
   * What happened when it ran, by the onboard clock its reports carry: "Ran 18:00:01.3 onboard ·
   * COMPLETED"; null until its reports are down.
   */
  run: string | null;
  /** Whether an Automatic Pass sent it, not the Operator. */
  automatic: boolean;
  /** Who queued it; null for an Automatic Pass's, or one from before there were accounts. */
  by: MadeBy | null;
};

/** The origin an Automatic Pass's Commands carry in Yamcs. */
export const AUTOMATIC_PASS = "automatic-pass";

/** Who queued a Command, from its origin, `operator-` and their account; null for any other. */
export function queuedBy(origin: string): MadeBy | null {
  const [, role, account] = /^(operator|instructor)-([0-9a-f-]{36})$/.exec(origin) ?? [];
  return account === undefined ? null : { role: role as MadeBy["role"], account };
}

/** The failure reasons BALKAN-2-SIM's reports carry, by number, as XTCE labels them. */
export const FAILURE_REASONS: Record<number, string> = {
  1: "unknown Command",
  2: "argument out of range",
  3: "not allowed in safe mode",
  4: "skipped in safe mode",
  5: "skipped, the Onboard Schedule disabled",
  6: "the Onboard Schedule is full",
  7: "its time has passed",
  8: "no such entry",
  9: "already time-tagged",
};

// How a skip report's reason reads after "Skipped 18:00:01.3 onboard ·".
const SKIP_REASONS: Record<number, string> = { 4: "safe mode", 5: "schedule disabled" };

// An entry runs at the Simulator's first tick at or after its time, a second apart at most; a
// report about the same sequence count further off is about another Command.
const RUN_REPORT_WINDOW_MS = 5000;

/** What a time-tagged Command's reports say happened when it ran, or null before they came. */
export function runLine(
  runAtMs: number,
  sequenceCount: number,
  reports: readonly VerificationReport[],
): string | null {
  const its = reports
    .filter(
      (report) =>
        report.sequenceCount === sequenceCount &&
        report.generationMs >= runAtMs - 1000 &&
        report.generationMs <= runAtMs + RUN_REPORT_WINDOW_MS,
    )
    .toSorted((first, second) => first.generationMs - second.generationMs);
  if (its.length === 0) return null;
  const at = formatOnboardTime(its[0].generationMs, its[0].generationMs);
  const reason = (report: VerificationReport) =>
    FAILURE_REASONS[report.reason ?? 0] ?? "no reason given";
  const skipped = its.find((report) => report.subtype === 4);
  if (skipped) return `Skipped ${at} · ${SKIP_REASONS[skipped.reason ?? 0] ?? reason(skipped)}`;
  const failed = its.find((report) => report.subtype === 2 || report.subtype === 8);
  if (failed) return `Ran ${at} · FAILED: ${reason(failed)}`;
  if (its.some((report) => report.subtype === 7)) return `Ran ${at} · COMPLETED`;
  return `Ran ${at} · ACCEPTED`;
}

const STEPS: { key: string; name: string }[] = [
  { key: "Acknowledge_Queued", name: "Queued" },
  { key: "Acknowledge_Released", name: "Released" },
  { key: "Acknowledge_Sent", name: "Sent" },
  { key: "Verifier_Acceptance", name: "Acceptance" },
  { key: "Verifier_Completion", name: "Completion" },
];

function formatClock(ms: number): string {
  return new Date(ms).toISOString().slice(11, 19);
}

/**
 * An onboard time, as a time-tagged Command is stored and its reports carry it, to 0.1 s:
 * "18:00:01.3 onboard" on the day of `nowMs`, "2026-10-30 18:00:01.3 onboard" on another.
 */
export function formatOnboardTime(ms: number, nowMs: number): string {
  const iso = new Date(Math.round(ms / 100) * 100).toISOString();
  const sameDay = iso.slice(0, 10) === new Date(nowMs).toISOString().slice(0, 10);
  return `${sameDay ? "" : `${iso.slice(0, 10)} `}${iso.slice(11, 21)} onboard`;
}

/** "18:00:00 UTC" on the day of `nowMs`, "2026-10-30 18:00:00 UTC" on another. */
export function formatRunTime(ms: number, nowMs: number): string {
  const iso = new Date(ms).toISOString();
  const sameDay = iso.slice(0, 10) === new Date(nowMs).toISOString().slice(0, 10);
  return `${sameDay ? "" : `${iso.slice(0, 10)} `}${iso.slice(11, 19)} UTC`;
}

function stageAndMessage(
  entry: HistoryEntry,
  held: HeldIds,
  nowMs: number,
): Pick<HistoryRow, "stage" | "message"> {
  const { attributes } = entry;
  const status = (key: string) => attributes[`${key}_Status`];
  const message = (key: string) => {
    const text = attributes[`${key}_Message`];
    return typeof text === "string" && text.length > 0 ? text : null;
  };
  for (const [key, name] of [
    ["Verifier_Acceptance", "acceptance"],
    ["Verifier_Completion", "completion"],
  ] as const) {
    if (status(key) === "NOK") {
      return {
        stage: "FAILED",
        message: `Failed at ${name}: ${message(key) ?? "no reason given"}`,
      };
    }
  }
  const released = status("Acknowledge_Released");
  if (released === "NOK" && message("Acknowledge_Released")?.startsWith("Rejected")) {
    return { stage: "REMOVED", message: "Removed from the queue" };
  }
  const unreleased = released === undefined && status("Acknowledge_Sent") === undefined;
  if (unreleased && status("Acknowledge_Queued") === "OK") {
    if (held?.has(entry.id) ?? true) return { stage: "QUEUED", message: "Waiting in the queue" };
    if (nowMs - entry.generationMs > LOST_TO_RESTART_AFTER_MS) {
      return { stage: "REMOVED", message: "Yamcs restarted" };
    }
  }
  for (const key of ["Acknowledge_Queued", "Acknowledge_Released", "Acknowledge_Sent"]) {
    if (status(key) === "NOK") {
      return { stage: "FAILED", message: `Not sent: ${message(key) ?? "no reason given"}` };
    }
  }
  if (status("Verifier_Acceptance") === "TIMEOUT") {
    return {
      stage: "TIMED OUT",
      message: `No acceptance report within ${ACCEPTANCE_WINDOW_S} s`,
    };
  }
  if (status("Verifier_Completion") === "TIMEOUT") {
    return {
      stage: "TIMED OUT",
      message: `No completion report within ${COMPLETION_WINDOW_S} s`,
    };
  }
  if (status("Verifier_Completion") === "OK") {
    const runAt = attributes.pus11ScheduleAt;
    return {
      stage: "COMPLETED",
      message:
        typeof runAt === "number" ? `Stored for ${formatOnboardTime(runAt, nowMs)}` : "Completed",
    };
  }
  if (status("Verifier_Acceptance") === "OK") return { stage: "ACCEPTED", message: "Accepted" };
  if (status("Acknowledge_Sent") === "OK") return { stage: "SENT", message: "Sent" };
  return { stage: "QUEUED", message: "Queued" };
}

/**
 * Turn one Yamcs command history entry into the row the history shows. `held` tells a Command
 * waiting in the queue from one a Yamcs restart lost; null until the queue has answered.
 */
export function historyRow(
  entry: HistoryEntry,
  held: HeldIds = null,
  nowMs = 0,
  reports: readonly VerificationReport[] = [],
): HistoryRow {
  const { attributes } = entry;
  const runAt = attributes.pus11ScheduleAt;
  const runAtMs = typeof runAt === "number" ? runAt : null;
  const sentTime = attributes.Acknowledge_Sent_Time;
  const sentMs = typeof sentTime === "number" ? sentTime : entry.generationMs;
  const sequenceCount = attributes["ccsds-seqcount"];
  const run =
    runAtMs !== null && typeof sequenceCount === "number"
      ? runLine(runAtMs, sequenceCount, reports)
      : null;
  const stage = stageAndMessage(entry, held, nowMs);
  return {
    id: entry.id,
    command: entry.name,
    arguments: entry.arguments.map((argument) => `${argument.name}=${argument.value}`).join(" "),
    values: Object.fromEntries(entry.arguments.map((argument) => [argument.name, argument.value])),
    sentAt: formatClock(sentMs),
    sentMs,
    ...stage,
    message: run ?? stage.message,
    sequenceCount: typeof sequenceCount === "number" ? sequenceCount : null,
    runAtMs,
    run,
    automatic: entry.origin === AUTOMATIC_PASS,
    by: queuedBy(entry.origin),
    steps: STEPS.flatMap(({ key, name }) => {
      const status = attributes[`${key}_Status`];
      if (typeof status !== "string") return [];
      const time = attributes[`${key}_Time`];
      return [{ name, status, time: typeof time === "number" ? formatClock(time) : null }];
    }),
  };
}

/** The Commands issued in the 24 hours before `nowMs`, the span every screen shows. */
export function issuedInLastDay(entries: readonly HistoryEntry[], nowMs: number): HistoryEntry[] {
  const since = nowMs - 24 * 60 * 60 * 1000;
  return entries.filter((entry) => entry.generationMs >= since);
}

/** The history's rows for the 24 hours before `nowMs`, newest first. */
export function historyRows(
  entries: readonly HistoryEntry[],
  nowMs: number,
  held: HeldIds = null,
  reports: readonly VerificationReport[] = [],
): HistoryRow[] {
  return issuedInLastDay(entries, nowMs)
    .map((entry) => historyRow(entry, held, nowMs, reports))
    .toSorted((first, second) => second.sentMs - first.sentMs);
}

/** The chip's colour for a stage: blue on the way, then green, red, amber. */
export function stageTone(
  stage: CommandStage,
): "info" | "nominal" | "alarm" | "warning" | "neutral" {
  switch (stage) {
    case "REMOVED":
      return "neutral";
    case "COMPLETED":
      return "nominal";
    case "FAILED":
      return "alarm";
    case "TIMED OUT":
      return "warning";
    default:
      return "info";
  }
}

/** One row of the next-pass queue card. */
export type QueueRow = {
  id: string;
  /** "001", in the order the Commands go up. */
  number: string;
  command: string;
  arguments: string;
  /** When it was queued, "14:32:07". */
  queuedAt: string;
};

/** The next-pass queue card's rows, in the order Release queue sends them. */
export function queueRows(queued: readonly QueuedCommand[]): QueueRow[] {
  return queued.map((command, index) => ({
    id: command.id,
    number: String(index + 1).padStart(3, "0"),
    command: command.name,
    arguments: Object.entries(command.values)
      .map(([name, value]) => `${name}=${value}`)
      .join(" "),
    queuedAt: formatClock(command.generationMs),
  }));
}
