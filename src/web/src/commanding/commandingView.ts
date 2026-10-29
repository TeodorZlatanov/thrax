import type { GroundStation } from "../orbit/flightDynamicsApi";
import { usablePasses } from "../passes/passGreying";
import type { PassesAnswer } from "../passes/passesApi";
import { formatCountdown, nextPass } from "../passes/passTimes";
import type { Contact } from "../telemetry/contactApi";
import type { HistoryEntry } from "./commandingApi";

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
  if (contactLost) return { line: EMULATOR_LOST, warning: true, sendBlocked: EMULATOR_LOST };
  if (contact === null) {
    return { line: "Checking the uplink", warning: false, sendBlocked: "Checking the uplink." };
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
    };
  }
  if (!next) {
    return {
      line: "No uplink pass in the next 24 hours",
      warning: false,
      sendBlocked: "No uplink station in contact. No uplink pass in the next 24 hours.",
    };
  }
  const name = names.get(next.station_id) ?? next.station_id.toUpperCase();
  const aosMs = Date.parse(next.aos);
  const countdown = formatCountdown(aosMs - nowMs);
  return {
    line: `No uplink station in contact · next AOS ${name} in ${countdown}`,
    warning: false,
    sendBlocked: `No uplink station in contact. Next AOS: ${name} ${formatUtcMinute(aosMs)} (in ${countdown}).`,
  };
}

/** A Command's stage on its way, as the history's chip names it. */
export type CommandStage = "QUEUED" | "SENT" | "ACCEPTED" | "COMPLETED" | "FAILED" | "TIMED OUT";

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
};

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

function stageAndMessage(
  attributes: Record<string, string | number>,
): Pick<HistoryRow, "stage" | "message"> {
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
  if (status("Verifier_Completion") === "OK") return { stage: "COMPLETED", message: "Completed" };
  if (status("Verifier_Acceptance") === "OK") return { stage: "ACCEPTED", message: "Accepted" };
  if (status("Acknowledge_Sent") === "OK") return { stage: "SENT", message: "Sent" };
  return { stage: "QUEUED", message: "Queued" };
}

/** Turn one Yamcs command history entry into the row the history shows. */
export function historyRow(entry: HistoryEntry): HistoryRow {
  const { attributes } = entry;
  const sentTime = attributes.Acknowledge_Sent_Time;
  const sentMs = typeof sentTime === "number" ? sentTime : entry.generationMs;
  const sequenceCount = attributes["ccsds-seqcount"];
  return {
    id: entry.id,
    command: entry.name,
    arguments: entry.arguments.map((argument) => `${argument.name}=${argument.value}`).join(" "),
    values: Object.fromEntries(entry.arguments.map((argument) => [argument.name, argument.value])),
    sentAt: formatClock(sentMs),
    sentMs,
    ...stageAndMessage(attributes),
    sequenceCount: typeof sequenceCount === "number" ? sequenceCount : null,
    steps: STEPS.flatMap(({ key, name }) => {
      const status = attributes[`${key}_Status`];
      if (typeof status !== "string") return [];
      const time = attributes[`${key}_Time`];
      return [{ name, status, time: typeof time === "number" ? formatClock(time) : null }];
    }),
  };
}

/** The history's rows for the 24 hours before `nowMs`, newest first. */
export function historyRows(entries: readonly HistoryEntry[], nowMs: number): HistoryRow[] {
  const since = nowMs - 24 * 60 * 60 * 1000;
  return entries
    .filter((entry) => entry.generationMs >= since)
    .map(historyRow)
    .toSorted((first, second) => second.sentMs - first.sentMs);
}

/** The chip's colour for a stage: blue on the way, then green, red, amber. */
export function stageTone(stage: CommandStage): "info" | "nominal" | "alarm" | "warning" {
  switch (stage) {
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
