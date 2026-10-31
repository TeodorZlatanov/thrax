/** The ops service's Logbook. */
export const LOGBOOK_URL = "/api/ops/logbook";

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
};

function isEntry(value: unknown): value is LogbookEntry {
  const entry = value as LogbookEntry | null;
  return (
    typeof entry?.id === "number" &&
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
export function logbookDayUrl(day: string, kinds: readonly EntryKind[]): string {
  const query = new URLSearchParams({ day });
  for (const kind of kinds) query.append("kind", kind);
  return `${LOGBOOK_URL}?${query.toString()}`;
}

/** Save a note; `corrects` is the id of the note it puts right. Rejects with the service's reason. */
export async function addNote(text: string, corrects: number | null): Promise<LogbookEntry> {
  const response = await fetch(`${LOGBOOK_URL}/notes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, corrects }),
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new Error("Couldn't save the note. Try again.");
  if (!isEntry(body)) throw new Error("The ops service sent an unexpected note");
  return body;
}
