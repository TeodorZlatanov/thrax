import { type MissionAddresses, opsMissionUrl } from "../mission/missionAddresses";
import { isMadeBy, type MadeBy } from "../names/madeBy";
import { askThrax } from "../session/askThrax";

const LOGBOOK_PATH = "/api/ops/logbook";

/** The mission's Logbook, read with `query` (such as `limit`, `since` or `kind`). */
export function logbookUrl(
  addresses: Pick<MissionAddresses, "mission">,
  query: URLSearchParams | Record<string, string> = {},
): string {
  const text = new URLSearchParams(query).toString();
  return opsMissionUrl(addresses, text ? `${LOGBOOK_PATH}?${text}` : LOGBOOK_PATH);
}

/** What a Logbook entry records. */
export type EntryKind =
  | "pass"
  | "command"
  | "mode"
  | "alarm"
  | "procedure"
  | "anomaly"
  | "handover"
  | "note";

const KINDS: readonly EntryKind[] = [
  "pass",
  "command",
  "mode",
  "alarm",
  "procedure",
  "anomaly",
  "handover",
  "note",
];

/** One Logbook entry, as the ops service gives it. */
export type LogbookEntry = {
  id: number;
  at: string;
  kind: EntryKind;
  text: string;
  /** What `subject_id` names: a station, a Command, a parameter, an alarm; null for a note. */
  subject_kind: string | null;
  subject_id: string | null;
  /** For a correction note, the id of the note it corrects. */
  corrects_entry_id: number | null;
  /** Whose it is: a spacecraft's Live Mission, or a Scenario run. */
  mission: string;
  /** Who did it; none for what no person did, or from before there were accounts. */
  by?: MadeBy | null;
};

function isEntry(value: unknown): value is LogbookEntry {
  const entry = value as LogbookEntry | null;
  return (
    typeof entry?.id === "number" &&
    typeof entry.mission === "string" &&
    isMadeBy(entry.by) &&
    !Number.isNaN(Date.parse(entry.at)) &&
    KINDS.includes(entry.kind) &&
    typeof entry.text === "string" &&
    (entry.subject_kind === null || typeof entry.subject_kind === "string") &&
    (entry.subject_id === null || typeof entry.subject_id === "string") &&
    (entry.corrects_entry_id === null || typeof entry.corrects_entry_id === "number")
  );
}

/** Check the ops service's answer to a Logbook read. */
export function parseLogbook(body: unknown): LogbookEntry[] {
  if (!Array.isArray(body) || !body.every(isEntry)) throw new Error("Not a Logbook answer");
  return body;
}

/** A UTC day's entries, `YYYY-MM-DD`, of the chosen kinds; every kind when none is chosen. */
export function logbookDayUrl(
  addresses: Pick<MissionAddresses, "mission">,
  day: string,
  kinds: readonly EntryKind[],
): string {
  const query = new URLSearchParams({ day });
  for (const kind of kinds) query.append("kind", kind);
  return logbookUrl(addresses, query);
}

/** Save a note; `corrects` is the id of the note it puts right. Rejects with the service's reason. */
export async function addNote(
  addresses: Pick<MissionAddresses, "mission">,
  text: string,
  corrects: number | null,
): Promise<LogbookEntry> {
  const response = await askThrax(opsMissionUrl(addresses, `${LOGBOOK_PATH}/notes`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, corrects }),
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new Error("Couldn't save the note. Try again.");
  if (!isEntry(body)) throw new Error("The ops service sent an unexpected note");
  return body;
}
