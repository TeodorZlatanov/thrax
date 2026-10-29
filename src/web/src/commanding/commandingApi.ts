import { isRecord } from "../telemetry/yamcsApi";

/** Where the Commanding screen reads and sends through Yamcs's API, for the app's instance. */
export const YAMCS_API = "/yamcs/api";
export const YAMCS_INSTANCE = "thrax";

/** A Command the Commanding screen offers, from Yamcs's spacecraft database. */
export type LibraryCommand = {
  name: string;
  /** "/BALKAN2/PING": how Yamcs's API names it. */
  qualifiedName: string;
  description: string;
  /** The library's group chip, such as "TEST". */
  group: string;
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

// The group chip on each Command the Commanding screen offers (an XTCE ancillary data entry).
const GROUP_KEY = "Thrax:Group";

function fail(what: string): never {
  throw new Error(`Yamcs sent an unexpected ${what}`);
}

/**
 * Check Yamcs's Command list and keep the Commands the Commanding screen offers: those with a
 * group, in the database's order.
 */
export function parseCommandList(body: unknown): LibraryCommand[] {
  if (!isRecord(body)) fail("Command list");
  const commands = body.commands ?? [];
  if (!Array.isArray(commands)) fail("Command list");
  return commands.flatMap((command): LibraryCommand[] => {
    if (!isRecord(command) || typeof command.name !== "string") fail("Command");
    if (typeof command.qualifiedName !== "string") fail("Command");
    const ancillary = isRecord(command.ancillaryData) ? command.ancillaryData[GROUP_KEY] : null;
    const group = isRecord(ancillary) ? ancillary.value : null;
    if (command.abstract === true || typeof group !== "string") return [];
    return [
      {
        name: command.name,
        qualifiedName: command.qualifiedName,
        description: typeof command.shortDescription === "string" ? command.shortDescription : "",
        group,
      },
    ];
  });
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
      const value = plainValue(assignment.value);
      return value === null ? [] : [{ name: assignment.name, value: String(value) }];
    }),
    attributes,
  };
}

/** Check Yamcs's command history answer; throws on a bad shape. */
export function parseCommandHistory(body: unknown): HistoryEntry[] {
  if (!isRecord(body)) fail("command history");
  const commands = body.commands ?? [];
  if (!Array.isArray(commands)) fail("command history");
  return commands.map(historyEntry);
}

/** The command history's address for the 24 hours before the start of `nowMs`'s minute. */
export function historyUrl(nowMs: number): string {
  const minute = Math.floor(nowMs / 60_000) * 60_000;
  const start = new Date(minute - 24 * 60 * 60 * 1000).toISOString();
  return `${YAMCS_API}/archive/${YAMCS_INSTANCE}/commands?start=${encodeURIComponent(start)}&limit=200`;
}

/** Yamcs's Command list, for the library. */
export const COMMAND_LIST_URL = `${YAMCS_API}/mdb/${YAMCS_INSTANCE}/commands?noAbstract=true`;

/**
 * Send a Command through Yamcs's realtime processor; resolves with its command id.
 * Rejects with Yamcs's own reason when it refuses the Command.
 */
export async function sendCommand(command: LibraryCommand): Promise<string> {
  const response = await fetch(
    `${YAMCS_API}/processors/${YAMCS_INSTANCE}/realtime/commands${command.qualifiedName}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    },
  );
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const reason = isRecord(body) && typeof body.msg === "string" ? body.msg : null;
    throw new Error(reason ?? `Yamcs refused the Command (HTTP ${response.status}).`);
  }
  if (!isRecord(body) || typeof body.id !== "string") fail("answer to a sent Command");
  return body.id;
}
