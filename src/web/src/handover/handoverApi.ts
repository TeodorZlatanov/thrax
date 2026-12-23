import { isMadeBy, type MadeBy } from "../names/madeBy";
import { askThrax } from "../session/askThrax";

/** The ops service's handovers. */
export const HANDOVERS_URL = "/api/ops/handovers";
export const DRAFT_START_URL = `${HANDOVERS_URL}/draft-start`;
export const UNREAD_HANDOVER_URL = `${HANDOVERS_URL}/unread`;

/** One item of a report, and the name of the spacecraft it is about. */
type OfSpacecraft<T> = T & { spacecraft: string };

/** The report as drafted, section by section, every spacecraft's; times are ISO UTC text. */
export type HandoverReport = {
  passes: OfSpacecraft<{
    station: string;
    aos: string;
    los: string;
    frames_received: number;
    frames_lost: number;
    best_link_margin_db: number;
    cut: boolean;
  }>[];
  open_alarms: OfSpacecraft<{
    level: string;
    subject: string;
    raised_at: string;
    state: string;
  }>[];
  open_anomalies: OfSpacecraft<{ number: number; title: string; state: string }>[];
  commands_sent: OfSpacecraft<{
    command: string;
    arguments: string;
    sent_at: string;
    stage: string;
  }>[];
  commands_queued: OfSpacecraft<{ command: string; arguments: string }>[];
  schedule: OfSpacecraft<{ runs_at: string; command: string; arguments: string }>[];
  notes: OfSpacecraft<{ at: string; text: string }>[];
};

/** A signed handover. */
export type Handover = {
  id: number;
  covers_from: string;
  covers_to: string;
  report: HandoverReport;
  summary: string;
  signed_at: string;
  read_at: string | null;
  /** Who signed it, and who marked it read; none from before there were accounts. */
  by?: MadeBy | null;
  read_by?: MadeBy | null;
};

const isText = (value: unknown): value is string => typeof value === "string";
const isTime = (value: unknown) => isText(value) && !Number.isNaN(Date.parse(value));
const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const listOf = (value: unknown, check: (item: Record<string, unknown>) => boolean) =>
  Array.isArray(value) &&
  value.every((item) => isRecord(item) && isText(item.spacecraft) && check(item));

function isReport(value: unknown): value is HandoverReport {
  return (
    isRecord(value) &&
    listOf(
      value.passes,
      (item) =>
        isText(item.station) &&
        isTime(item.aos) &&
        isTime(item.los) &&
        typeof item.frames_received === "number" &&
        typeof item.frames_lost === "number" &&
        typeof item.best_link_margin_db === "number" &&
        typeof item.cut === "boolean",
    ) &&
    listOf(
      value.open_alarms,
      (item) =>
        isText(item.level) && isText(item.subject) && isTime(item.raised_at) && isText(item.state),
    ) &&
    listOf(
      value.open_anomalies,
      (item) => typeof item.number === "number" && isText(item.title) && isText(item.state),
    ) &&
    listOf(
      value.commands_sent,
      (item) =>
        isText(item.command) &&
        isText(item.arguments) &&
        isTime(item.sent_at) &&
        isText(item.stage),
    ) &&
    listOf(value.commands_queued, (item) => isText(item.command) && isText(item.arguments)) &&
    listOf(
      value.schedule,
      (item) => isTime(item.runs_at) && isText(item.command) && isText(item.arguments),
    ) &&
    listOf(value.notes, (item) => isTime(item.at) && isText(item.text))
  );
}

function isHandover(value: unknown): value is Handover {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    isTime(value.covers_from) &&
    isTime(value.covers_to) &&
    isReport(value.report) &&
    isText(value.summary) &&
    isTime(value.signed_at) &&
    (value.read_at === null || isTime(value.read_at)) &&
    isMadeBy(value.by) &&
    isMadeBy(value.read_by)
  );
}

/** Check one handover. */
export function parseHandover(body: unknown): Handover {
  if (!isHandover(body)) throw new Error("Not a handover");
  return body;
}

/** Check the answer for the unread handover, wrapped so null is an answer too. */
export function parseUnreadHandover(body: unknown): { handover: Handover | null } {
  return { handover: body === null ? null : parseHandover(body) };
}

/** Check when the next draft starts. */
export function parseDraftStart(body: unknown): { coversFromMs: number } {
  const start = isRecord(body) ? body.covers_from : null;
  if (!isTime(start)) throw new Error("Not a draft start");
  return { coversFromMs: Date.parse(start as string) };
}

/** One handover's address. */
export function handoverUrl(id: number): string {
  return `${HANDOVERS_URL}/${id}`;
}

async function send(url: string, body: object | null): Promise<Handover> {
  let response: Response;
  try {
    response = await askThrax(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body === null ? null : JSON.stringify(body),
    });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (answer as { detail?: unknown } | null)?.detail;
    throw new Error(isText(detail) ? detail : "Couldn't reach the ops service. Try again.");
  }
  return parseHandover(answer);
}

/** Sign a handover over `coversFromMs` to `coversToMs`; rejects if another was signed since. */
export function signHandover(
  coversFromMs: number,
  coversToMs: number,
  report: HandoverReport,
  summary: string,
): Promise<Handover> {
  return send(HANDOVERS_URL, {
    covers_from: new Date(coversFromMs).toISOString(),
    covers_to: new Date(coversToMs).toISOString(),
    report,
    summary,
  });
}

/** Mark a handover read, so S8 stops showing it. */
export function markHandoverRead(id: number): Promise<Handover> {
  return send(`${handoverUrl(id)}/read`, null);
}
