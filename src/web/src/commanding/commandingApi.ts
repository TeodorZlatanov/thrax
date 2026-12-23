import { parseTimeText } from "../clock/timeText";
import type { SpacecraftIdentity } from "../mission/fleetApi";
import type { MissionAddresses } from "../mission/missionAddresses";
import { isRecord } from "../telemetry/yamcsApi";
import type { YamcsInstance, YamcsRecord } from "../yamcsFeed/useYamcsRecord";
import { askThrax } from "../session/askThrax";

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
  /** Its heading in the library, such as "TEST". */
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
  /** Who issued it: the browser's address, or "automatic-pass"; empty when Yamcs gives none. */
  origin: string;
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
    origin: typeof command.origin === "string" ? command.origin : "",
    arguments: assignments.flatMap((assignment) => {
      if (!isRecord(assignment) || assignment.userInput !== true) return [];
      if (typeof assignment.name !== "string") return [];
      const value = argumentText(assignment.value);
      return value === null ? [] : [{ name: assignment.name, value }];
    }),
    attributes,
  };
}

function queuedCommand(command: unknown): QueuedCommand {
  const { id, name, generationMs, arguments: given } = historyEntry(command);
  const values = Object.fromEntries(given.map((argument) => [argument.name, argument.value]));
  return { id, name, generationMs, values };
}

function oldestFirst(queue: readonly QueuedCommand[]): QueuedCommand[] {
  return queue.toSorted((first, second) => first.generationMs - second.generationMs);
}

/** Check Yamcs's list of the Commands held in the next-pass queue; throws on a bad shape. */
export function parseQueue(body: unknown): QueuedCommand[] {
  if (!isRecord(body)) fail("queue answer");
  const commands = body.commands ?? [];
  if (!Array.isArray(commands)) fail("queue answer");
  return oldestFirst(commands.map(queuedCommand));
}

/** The queue after one of Yamcs's queue events: a Command put in it, released or rejected. */
function withQueueEvent(queue: readonly QueuedCommand[], event: unknown): QueuedCommand[] {
  if (!isRecord(event)) fail("queue event");
  const command = queuedCommand(event.data);
  const others = queue.filter((each) => each.id !== command.id);
  switch (event.type) {
    case "COMMAND_ADDED":
    case "COMMAND_UPDATED":
      return oldestFirst([...others, command]);
    case "COMMAND_SENT":
    case "COMMAND_REJECTED":
      return others;
    default:
      return fail("queue event");
  }
}

/** Check Yamcs's command history answer; throws on a bad shape. */
export function parseCommandHistory(body: unknown): HistoryEntry[] {
  if (!isRecord(body)) fail("command history");
  const commands = body.commands ?? [];
  if (!Array.isArray(commands)) fail("command history");
  return commands.map(historyEntry);
}

// The most Commands the history holds; Yamcs lists the newest first.
const HISTORY_LIMIT = 200;

/**
 * The history with one entry of Yamcs's `commands` subscription. The first entry about a Command
 * is whole; each later one carries only the attributes that changed.
 */
function withHistoryEntry(history: readonly HistoryEntry[], data: unknown): HistoryEntry[] {
  const entry = historyEntry(data);
  const known = history.find((each) => each.id === entry.id);
  if (known === undefined) {
    // A change to a Command that is neither read nor heard whole is to one older than the history.
    const whole = isRecord(data) && data.assignments !== undefined;
    return whole ? [entry, ...history].slice(0, HISTORY_LIMIT) : [...history];
  }
  const changed = {
    ...known,
    attributes: { ...known.attributes, ...entry.attributes },
  };
  return history.map((each) => (each === known ? changed : each));
}

/** The newest Commands sent, queued or refused, however old. */
export const COMMAND_HISTORY: YamcsRecord<HistoryEntry[]> = {
  url: ({ yamcsInstance }) =>
    `${YAMCS_API}/archive/${yamcsInstance}/commands?order=desc&limit=${HISTORY_LIMIT}`,
  parse: parseCommandHistory,
  subscription: ({ yamcsInstance }) => ({
    topic: "commands",
    options: { instance: yamcsInstance, processor: "realtime", ignorePastCommands: false },
  }),
  change: withHistoryEntry,
};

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

function verificationReport(packet: unknown, generationTime: unknown): VerificationReport {
  if (typeof packet !== "string" || typeof generationTime !== "string") fail("report");
  const generationMs = Date.parse(generationTime);
  const octets = decodeBase64(packet);
  if (Number.isNaN(generationMs) || octets.length < REASON_OCTET) fail("report");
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
  return packets.map((archived) =>
    isRecord(archived)
      ? verificationReport(archived.packet, archived.generationTime)
      : fail("archived reports"),
  );
}

// The most reports read; Yamcs lists the newest first. A Command has two, or three if time-tagged.
const REPORTS_LIMIT = 1000;

function sameReport(first: VerificationReport, second: VerificationReport): boolean {
  return (
    first.subtype === second.subtype &&
    first.apid === second.apid &&
    first.sequenceCount === second.sequenceCount &&
    first.generationMs === second.generationMs
  );
}

/** The reports with one that has just come down, as Yamcs's `containers` subscription gives it. */
function withReport(reports: readonly VerificationReport[], data: unknown): VerificationReport[] {
  if (!isRecord(data)) fail("report");
  const report = verificationReport(data.binary, data.generationTime);
  const others = reports.filter((each) => !sameReport(each, report));
  return [report, ...others].slice(0, REPORTS_LIMIT);
}

/** The newest PUS 1 reports. */
export const VERIFICATION_REPORTS: YamcsRecord<VerificationReport[]> = {
  url: ({ yamcsInstance }) => {
    const names = REPORT_CONTAINERS.map((name) => `name=%2FBALKAN2%2F${name}`).join("&");
    return `${YAMCS_API}/archive/${yamcsInstance}/packets?${names}&order=desc&limit=${REPORTS_LIMIT}`;
  },
  parse: parseVerificationReports,
  // A report kept onboard until contact comes down on the live channel too, never the dump's.
  subscription: ({ yamcsInstance }) => ({
    topic: "containers",
    options: {
      instance: yamcsInstance,
      processor: "realtime",
      names: REPORT_CONTAINERS.map((name) => `/BALKAN2/${name}`),
    },
  }),
  change: withReport,
};

/** The Onboard Schedule's own Commands' group: on its screen, not in S5's library. */
export const SCHEDULE_GROUP = "SCHEDULE";

/** What only a spacecraft with an imager answers to: its captures and its Payload Store. */
const IMAGER_COMMANDS = ["IMG_CAPTURE", "PAYLOAD_LIST", "PAYLOAD_DELETE", "FS_DOWNLINK"];

/** One heading of the Command library and the Commands under it. */
export type LibraryGroup = { name: string; commands: LibraryCommand[] };

/** The library under one heading per group, groups and Commands in the spacecraft database's order. */
export function libraryGroups(commands: readonly LibraryCommand[]): LibraryGroup[] {
  const groups = new Map<string, LibraryCommand[]>();
  for (const command of commands) {
    const group = groups.get(command.group);
    if (group) group.push(command);
    else groups.set(command.group, [command]);
  }
  return [...groups].map(([name, grouped]) => ({ name, commands: grouped }));
}

/** The Commands S5's library, and the add entry form, offer for `spacecraft`. */
export function libraryFor(
  commands: readonly LibraryCommand[],
  spacecraft: Pick<SpacecraftIdentity, "hasImager">,
): LibraryCommand[] {
  return commands.filter(
    (each) =>
      each.group !== SCHEDULE_GROUP &&
      (spacecraft.hasImager || !IMAGER_COMMANDS.includes(each.name)),
  );
}

/** Yamcs's Command list, for the library. */
export function commandListUrl(addresses: MissionAddresses): string {
  return `${YAMCS_API}/mdb/${addresses.yamcsInstance}/commands?noAbstract=true`;
}

function queueUrl({ yamcsInstance }: YamcsInstance): string {
  return `${YAMCS_API}/processors/${yamcsInstance}/realtime/queues/next-pass/commands`;
}

/** The Commands held in the next-pass queue, the only Command queue (D13), oldest first. */
export const NEXT_PASS_QUEUE: YamcsRecord<QueuedCommand[]> = {
  url: queueUrl,
  parse: parseQueue,
  subscription: ({ yamcsInstance }) => ({
    topic: "queue-events",
    options: { instance: yamcsInstance, processor: "realtime" },
  }),
  change: withQueueEvent,
};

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
  const response = await askThrax(`${queueUrl(addresses)}/${encodeURIComponent(id)}:${action}`, {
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
  const response = await askThrax(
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
