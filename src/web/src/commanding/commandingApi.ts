import { parseTimeText } from "../clock/timeText";
import type { MissionAddresses } from "../mission/missionAddresses";
import { isRecord } from "../telemetry/yamcsApi";

/** Yamcs's API, shared by every mission; each mission has its own instance in it. */
export const YAMCS_API = "/yamcs/api";

/** One argument the Operator gives a Command, with what Yamcs accepts for it. */
export type CommandArgument =
  | { name: string; kind: "enumeration"; choices: string[] }
  | { name: string; kind: "integer"; min: number; max: number; unit: string }
  /** A number with a fractional part, such as ADCS_TARGET's latitude. */
  | { name: string; kind: "decimal"; min: number; max: number; unit: string }
  /** A time, typed as "2026-10-30 03:00:00", as packet times show it. */
  | { name: string; kind: "time" };

/**
 * When a Command needs a second confirmation: never, always, or when one argument has one value
 * (SET_MODE with the Mode SAFE).
 */
export type RiskyRule =
  | { kind: "never" }
  | { kind: "always" }
  | { kind: "when"; argument: string; value: string };

/** A Command the Commanding screen offers, from Yamcs's spacecraft database. */
export type LibraryCommand = {
  name: string;
  /** "/BALKAN2/PING": how Yamcs's API names it. */
  qualifiedName: string;
  description: string;
  /** The library's group chip, such as "TEST". */
  group: string;
  arguments: CommandArgument[];
  risky: RiskyRule;
};

/** A Command waiting in the next-pass queue, oldest first. */
export type QueuedCommand = {
  id: string;
  name: string;
  generationMs: number;
  /** The Operator's arguments by name. */
  values: Record<string, string>;
};

/** One Command from Yamcs's command history, its attributes as plain values. */
export type HistoryEntry = {
  id: string;
  /** "PING", without the space system. */
  name: string;
  generationMs: number;
  /** The arguments the Operator gave, in order; the ones fixed by the database are left out. */
  arguments: { name: string; value: string }[];
  /** Yamcs's attributes by key, such as `Verifier_Acceptance_Status`; times as ms since the epoch. */
  attributes: Record<string, string | number>;
};

// The group chip on each Command the Commanding screen offers, and when it is risky (XTCE
// ancillary data entries).
const GROUP_KEY = "Thrax:Group";
const RISKY_KEY = "Thrax:Risky";

/** Throw for an answer from Yamcs that isn't the shape expected, naming what it should have been. */
export function fail(what: string): never {
  throw new Error(`Yamcs sent an unexpected ${what}`);
}

// The library's groups in the app flow's order; a group not listed goes last.
const GROUP_ORDER = [
  "TEST",
  "MODE",
  "HOUSEKEEPING",
  "TRANSMITTER",
  "ONBOARD STORE",
  "TIME",
  "ADCS",
  "THERMAL",
];

function groupRank(group: string): number {
  const rank = GROUP_ORDER.indexOf(group);
  return rank === -1 ? GROUP_ORDER.length : rank;
}

/**
 * Check Yamcs's Command list and keep the Commands the Commanding screen offers: those with a
 * group, in the app flow's group order, and by name within a group.
 */
export function parseCommandList(body: unknown): LibraryCommand[] {
  if (!isRecord(body)) fail("Command list");
  const commands = body.commands ?? [];
  if (!Array.isArray(commands)) fail("Command list");
  return parseCommands(commands).toSorted(
    (first, second) =>
      groupRank(first.group) - groupRank(second.group) || first.name.localeCompare(second.name),
  );
}

function parseCommands(commands: unknown[]): LibraryCommand[] {
  return commands.flatMap((command): LibraryCommand[] => {
    if (!isRecord(command) || typeof command.name !== "string") fail("Command");
    if (typeof command.qualifiedName !== "string") fail("Command");
    const group = ancillary(command, GROUP_KEY);
    if (command.abstract === true || group === null) return [];
    const commandArguments = Array.isArray(command.argument) ? command.argument : [];
    return [
      {
        name: command.name,
        qualifiedName: command.qualifiedName,
        description: typeof command.shortDescription === "string" ? command.shortDescription : "",
        group,
        arguments: commandArguments.map(parseArgument),
        risky: riskyRule(ancillary(command, RISKY_KEY)),
      },
    ];
  });
}

function ancillary(command: Record<string, unknown>, key: string): string | null {
  const data = isRecord(command.ancillaryData) ? command.ancillaryData[key] : null;
  return isRecord(data) && typeof data.value === "string" ? data.value : null;
}

function parseArgument(argument: unknown): CommandArgument {
  if (!isRecord(argument) || typeof argument.name !== "string" || !isRecord(argument.type)) {
    fail("Command argument");
  }
  const { name, type } = argument;
  if (type.engType === "enumeration" && Array.isArray(type.enumValue)) {
    const choices = type.enumValue.map((entry) =>
      isRecord(entry) && typeof entry.label === "string" ? entry.label : fail("enumeration"),
    );
    return { name, kind: "enumeration", choices };
  }
  if (
    (type.engType === "integer" || type.engType === "float") &&
    typeof type.rangeMin === "number"
  ) {
    if (typeof type.rangeMax !== "number") fail(`${type.engType} range`);
    const units = Array.isArray(type.unitSet) ? type.unitSet : [];
    const unit = isRecord(units[0]) && typeof units[0].unit === "string" ? units[0].unit : "";
    const kind = type.engType === "integer" ? "integer" : "decimal";
    return { name, kind, min: type.rangeMin, max: type.rangeMax, unit };
  }
  if (type.engType === "time") return { name, kind: "time" };
  return fail(`argument type ${String(type.engType)}`);
}

function riskyRule(text: string | null): RiskyRule {
  if (text === null) return { kind: "never" };
  if (text === "always") return { kind: "always" };
  const [argument, value] = text.split("=");
  if (!argument || !value) fail("risky rule");
  return { kind: "when", argument, value };
}

function plainValue(value: unknown): string | number | null {
  if (!isRecord(value)) return null;
  if (value.type === "TIMESTAMP" && typeof value.stringValue === "string") {
    const ms = Date.parse(value.stringValue);
    return Number.isNaN(ms) ? null : ms;
  }
  const found = Object.entries(value).find(([key]) => key !== "type");
  const plain = found?.[1];
  if (typeof plain === "string" || typeof plain === "number") return plain;
  return null;
}

/** An argument as the Operator wrote it: a time as "2026-10-30 03:00:00", as its field takes it. */
function argumentText(value: unknown): string | null {
  const plain = plainValue(value);
  if (plain === null) return null;
  if (isRecord(value) && value.type === "TIMESTAMP") {
    return new Date(plain).toISOString().slice(0, 19).replace("T", " ");
  }
  return String(plain);
}

function historyEntry(command: unknown): HistoryEntry {
  if (!isRecord(command) || typeof command.id !== "string") fail("command history entry");
  if (typeof command.commandName !== "string" || typeof command.generationTime !== "string") {
    fail("command history entry");
  }
  const generationMs = Date.parse(command.generationTime);
  if (Number.isNaN(generationMs)) fail("command history time");
  const attributes: Record<string, string | number> = {};
  for (const attribute of Array.isArray(command.attr) ? command.attr : []) {
    if (!isRecord(attribute) || typeof attribute.name !== "string") continue;
    const value = plainValue(attribute.value);
    if (value !== null) attributes[attribute.name] = value;
  }
  const assignments = Array.isArray(command.assignments) ? command.assignments : [];
  return {
    id: command.id,
    name: command.commandName.split("/").at(-1) ?? command.commandName,
    generationMs,
    arguments: assignments.flatMap((assignment) => {
      if (!isRecord(assignment) || assignment.userInput !== true) return [];
      if (typeof assignment.name !== "string") return [];
      const value = argumentText(assignment.value);
      return value === null ? [] : [{ name: assignment.name, value }];
    }),
    attributes,
  };
}

/** Check Yamcs's list of the Commands held in the next-pass queue; throws on a bad shape. */
export function parseQueue(body: unknown): QueuedCommand[] {
  if (!isRecord(body)) fail("queue answer");
  const commands = body.commands ?? [];
  if (!Array.isArray(commands)) fail("queue answer");
  return commands
    .map((command) => {
      const entry = historyEntry(command);
      return {
        id: entry.id,
        name: entry.name,
        generationMs: entry.generationMs,
        values: Object.fromEntries(entry.arguments.map(({ name, value }) => [name, value])),
      };
    })
    .toSorted((first, second) => first.generationMs - second.generationMs);
}

/** Check Yamcs's command history answer; throws on a bad shape. */
export function parseCommandHistory(body: unknown): HistoryEntry[] {
  if (!isRecord(body)) fail("command history");
  const commands = body.commands ?? [];
  if (!Array.isArray(commands)) fail("command history");
  return commands.map(historyEntry);
}

/** The command history's address for the 24 hours before the start of `nowMs`'s minute. */
export function historyUrl(addresses: MissionAddresses, nowMs: number): string {
  const minute = Math.floor(nowMs / 60_000) * 60_000;
  const start = new Date(minute - 24 * 60 * 60 * 1000).toISOString();
  return `${YAMCS_API}/archive/${addresses.yamcsInstance}/commands?start=${encodeURIComponent(start)}&limit=200`;
}

/** A PUS 1 report BALKAN-2-SIM sent down, as Yamcs archived it. */
export type VerificationReport = {
  /** 1 accepted, 2 refused, 4 skipped, 7 completed, 8 failed. */
  subtype: number;
  /** The APID and sequence count of the Command it is about. */
  apid: number;
  sequenceCount: number;
  /** The failure reason's number, for subtypes 2, 4 and 8; null otherwise. */
  reason: number | null;
  /** When BALKAN-2-SIM made it: for a time-tagged Command, when it ran or was skipped. */
  generationMs: number;
};

// Every container a PUS 1 report is archived under: Yamcs files a packet under its most specific one.
const REPORT_CONTAINERS = [
  "verification_report",
  "acceptance_failure",
  "start_failure",
  "completion_failure",
];

// Octets into the packet, after the primary header (6) and the PUS-C TM secondary header (13).
const SUBTYPE_OCTET = 8;
const REQUEST_ID_OCTET = 19;
const REASON_OCTET = 23;
const FAILURE_SUBTYPES = new Set([2, 4, 8]);

/** The octets of a base64 field in a Yamcs answer, such as an archived packet. */
export function decodeBase64(text: string): Uint8Array {
  return Uint8Array.from(atob(text), (character) => character.charCodeAt(0));
}

function verificationReport(packet: unknown): VerificationReport {
  if (
    !isRecord(packet) ||
    typeof packet.packet !== "string" ||
    typeof packet.generationTime !== "string"
  ) {
    fail("archived report");
  }
  const generationMs = Date.parse(packet.generationTime);
  const octets = decodeBase64(packet.packet);
  if (Number.isNaN(generationMs) || octets.length < REASON_OCTET) fail("archived report");
  const subtype = octets[SUBTYPE_OCTET];
  const word = (at: number) => (octets[at] << 8) | octets[at + 1];
  return {
    subtype,
    apid: word(REQUEST_ID_OCTET) & 0x7ff,
    sequenceCount: word(REQUEST_ID_OCTET + 2) & 0x3fff,
    reason:
      FAILURE_SUBTYPES.has(subtype) && octets.length > REASON_OCTET ? octets[REASON_OCTET] : null,
    generationMs,
  };
}

/** Check Yamcs's archived PUS 1 reports; throws on a bad shape. */
export function parseVerificationReports(body: unknown): VerificationReport[] {
  if (!isRecord(body)) fail("archived reports");
  const packets = body.packet ?? [];
  if (!Array.isArray(packets)) fail("archived reports");
  return packets.map(verificationReport);
}

/** The archived PUS 1 reports' address, for the same 24 hours as the command history. */
export function reportsUrl(addresses: MissionAddresses, nowMs: number): string {
  const minute = Math.floor(nowMs / 60_000) * 60_000;
  const start = new Date(minute - 24 * 60 * 60 * 1000).toISOString();
  const names = REPORT_CONTAINERS.map((name) => `name=%2FBALKAN2%2F${name}`).join("&");
  return `${YAMCS_API}/archive/${addresses.yamcsInstance}/packets?${names}&start=${encodeURIComponent(start)}&limit=1000`;
}

/** The Onboard Schedule's own Commands' group: on its screen, not in S5's library. */
export const SCHEDULE_GROUP = "SCHEDULE";

/** Whether S5's library, and the add entry form, offer `command`. */
export function inLibrary(command: LibraryCommand): boolean {
  return command.group !== SCHEDULE_GROUP;
}

/** Yamcs's Command list, for the library. */
export function commandListUrl(addresses: MissionAddresses): string {
  return `${YAMCS_API}/mdb/${addresses.yamcsInstance}/commands?noAbstract=true`;
}

/** The Commands held in the next-pass queue, the only Command queue (D13). */
export function queueUrl(addresses: MissionAddresses): string {
  return `${YAMCS_API}/processors/${addresses.yamcsInstance}/realtime/queues/next-pass/commands`;
}

async function yamcsReason(response: Response): Promise<string> {
  const body: unknown = await response.json().catch(() => null);
  return isRecord(body) && typeof body.msg === "string"
    ? body.msg
    : `Yamcs refused (HTTP ${response.status}).`;
}

/**
 * Release a held Command (accept) or take it out of the queue (reject); Yamcs records a rejected
 * one as never released. Rejects with Yamcs's reason when it refuses.
 */
export async function releaseCommand(
  addresses: MissionAddresses,
  id: string,
  action: "accept" | "reject",
): Promise<void> {
  const response = await fetch(`${queueUrl(addresses)}/${encodeURIComponent(id)}:${action}`, {
    method: "POST",
  });
  if (!response.ok) throw new Error(await yamcsReason(response));
}

let sequenceNumber = Date.now() % 1_000_000_000;

/** The next Command's sequence number: counting up from the page's load, so two tabs rarely meet. */
function nextSequenceNumber(): number {
  sequenceNumber = (sequenceNumber + 1) % 2_000_000_000;
  return sequenceNumber;
}

/**
 * Issue a Command through Yamcs's realtime processor, where it waits in the next-pass queue;
 * resolves with its command id. Rejects with Yamcs's own reason when it refuses the Command.
 */
export async function issueCommand(
  addresses: MissionAddresses,
  command: Pick<LibraryCommand, "qualifiedName" | "arguments">,
  values: Readonly<Record<string, string>>,
  runAtMs: number | null = null,
): Promise<string> {
  // Yamcs names a Command by its generation time, origin and sequence number. A paused Scenario
  // clock gives Commands sent together one time, so each takes its own number from here.
  const request: Record<string, unknown> = {
    args: commandArgs(command, values),
    sequenceNumber: nextSequenceNumber(),
  };
  // Yamcs wraps a Command with this option in a TC[11,4] insert for the Onboard Schedule. A
  // TIMESTAMP value would be Yamcs's own time, 37 leap seconds off, so the time goes as UTC text.
  if (runAtMs !== null) {
    request.extra = {
      pus11ScheduleAt: { type: "STRING", stringValue: new Date(runAtMs).toISOString() },
    };
  }
  const response = await fetch(
    `${YAMCS_API}/processors/${addresses.yamcsInstance}/realtime/commands${command.qualifiedName}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    },
  );
  if (!response.ok) throw new Error(await yamcsReason(response));
  const body: unknown = await response.json().catch(() => null);
  if (!isRecord(body) || typeof body.id !== "string") fail("answer to a sent Command");
  return body.id;
}

/** The Operator's values as Yamcs takes them: numbers for numbers, labels for enumerations. */
/** A time argument as Yamcs reads it, "2026-10-30T03:00:00Z", or the text as typed if it isn't one. */
function timeArgument(text: string): string {
  const ms = parseTimeText(text);
  return ms === null ? text : new Date(ms).toISOString().replace(".000Z", "Z");
}

export function commandArgs(
  command: Pick<LibraryCommand, "arguments">,
  values: Readonly<Record<string, string>>,
): Record<string, string | number> {
  return Object.fromEntries(
    command.arguments.map((argument) => {
      const value = values[argument.name] ?? "";
      if (argument.kind === "integer" || argument.kind === "decimal") {
        return [argument.name, Number(value)];
      }
      if (argument.kind === "time") return [argument.name, timeArgument(value)];
      return [argument.name, value];
    }),
  );
}
