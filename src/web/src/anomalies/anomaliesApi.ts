import { type MissionAddresses, opsMissionUrl } from "../mission/missionAddresses";
import { isMadeBy, type MadeBy } from "../names/madeBy";
import { askThrax } from "../session/askThrax";

const ANOMALIES_PATH = "/api/ops/anomalies";

/** The mission's Anomalies. */
export function anomaliesUrl(addresses: Pick<MissionAddresses, "mission">): string {
  return opsMissionUrl(addresses, ANOMALIES_PATH);
}

/** Where an Anomaly stands. */
export type AnomalyState = "OPEN" | "INVESTIGATING" | "CLOSED";

/** What a link points at. */
export type LinkKind = "alarm" | "entry" | "run";

/** A saved Telemetry view: a parameter over a time range. */
export type TelemetryView = {
  id: number;
  parameter: string;
  start: string;
  end: string;
  added_at: string;
};

/** A linked alarm, Logbook entry or run, with the label it read as when linked. */
export type AnomalyLink = {
  id: number;
  kind: LinkKind;
  /** The alarm's identity, the entry's id or the run's id. */
  target: string;
  label: string;
  added_at: string;
};

/** One step in an Anomaly's history. */
export type StateChange = {
  at: string;
  state: AnomalyState;
  resolution: string | null;
  /** Who did it; none for what no person did, or from before there were accounts. */
  by?: MadeBy | null;
};

/** An Anomaly as S12's list shows it. */
export type AnomalySummary = {
  number: number;
  title: string;
  state: AnomalyState;
  opened_at: string;
  changed_at: string;
  /** Whose it is: a spacecraft's Live Mission, or a Scenario run. */
  mission: string;
};

/** One Anomaly with its evidence and history. */
export type Anomaly = AnomalySummary & {
  description: string;
  resolution: string | null;
  views: TelemetryView[];
  links: AnomalyLink[];
  changes: StateChange[];
};

/** A view to save. */
export type NewView = { parameter: string; start: string; end: string };

/** A link to add. */
export type NewLink = { kind: LinkKind; target: string; label: string };

const STATES: readonly string[] = ["OPEN", "INVESTIGATING", "CLOSED"];
const KINDS: readonly string[] = ["alarm", "entry", "run"];

const isText = (value: unknown): value is string => typeof value === "string";
const isTime = (value: unknown) => isText(value) && !Number.isNaN(Date.parse(value));
const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null;

function isSummary(value: unknown): value is AnomalySummary {
  return (
    isRecord(value) &&
    typeof value.number === "number" &&
    isText(value.mission) &&
    isText(value.title) &&
    STATES.includes(value.state as string) &&
    isTime(value.opened_at) &&
    isTime(value.changed_at)
  );
}

function isView(value: unknown): value is TelemetryView {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    isText(value.parameter) &&
    isTime(value.start) &&
    isTime(value.end) &&
    isTime(value.added_at)
  );
}

function isLink(value: unknown): value is AnomalyLink {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    KINDS.includes(value.kind as string) &&
    isText(value.target) &&
    isText(value.label) &&
    isTime(value.added_at)
  );
}

function isChange(value: unknown): value is StateChange {
  return (
    isRecord(value) &&
    isTime(value.at) &&
    STATES.includes(value.state as string) &&
    (value.resolution === null || isText(value.resolution)) &&
    isMadeBy(value.by)
  );
}

function isAnomaly(value: unknown): value is Anomaly {
  return (
    isRecord(value) &&
    isSummary(value as unknown) &&
    isText(value.description) &&
    (value.resolution === null || isText(value.resolution)) &&
    Array.isArray(value.views) &&
    value.views.every(isView) &&
    Array.isArray(value.links) &&
    value.links.every(isLink) &&
    Array.isArray(value.changes) &&
    value.changes.every(isChange)
  );
}

/** Check the list of Anomalies. */
export function parseAnomalies(body: unknown): AnomalySummary[] {
  if (!Array.isArray(body) || !body.every(isSummary)) throw new Error("Not a list of Anomalies");
  return body;
}

/** Check one Anomaly. */
export function parseAnomaly(body: unknown): Anomaly {
  if (!isAnomaly(body)) throw new Error("Not an Anomaly");
  return body;
}

/** One of the mission's Anomalies, or `part` of it, such as "/state". */
export function anomalyUrl(addresses: MissionAddresses, number: number, part = ""): string {
  return opsMissionUrl(addresses, `${ANOMALIES_PATH}/${number}${part}`);
}

async function send(url: string, method: string, body: object): Promise<Anomaly> {
  let response: Response;
  try {
    response = await askThrax(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    // A refusal says why in words S12 can show: "End must be after the start".
    const detail = (answer as { detail?: unknown } | null)?.detail;
    throw new Error(isText(detail) ? detail : "Couldn't reach the ops service. Try again.");
  }
  return parseAnomaly(answer);
}

/** Open an Anomaly, with the first links and views it comes with from S9 or S11. */
export function openAnomaly(
  addresses: MissionAddresses,
  title: string,
  description = "",
  links: readonly NewLink[] = [],
  views: readonly NewView[] = [],
): Promise<Anomaly> {
  return send(anomaliesUrl(addresses), "POST", { title, description, links, views });
}

/** Change the title or description. */
export function editAnomaly(
  addresses: MissionAddresses,
  number: number,
  title: string,
  description: string,
): Promise<Anomaly> {
  return send(anomalyUrl(addresses, number), "PATCH", { title, description });
}

/** Start investigating, close with a resolution, or reopen. */
export function changeAnomalyState(
  addresses: MissionAddresses,
  number: number,
  state: AnomalyState,
  resolution: string | null = null,
): Promise<Anomaly> {
  return send(anomalyUrl(addresses, number, "/state"), "POST", { state, resolution });
}

/** Save a Telemetry view. */
export function addView(
  addresses: MissionAddresses,
  number: number,
  view: NewView,
): Promise<Anomaly> {
  return send(anomalyUrl(addresses, number, "/views"), "POST", view);
}

/** Link an alarm, a Logbook entry or a run. */
export function addLink(
  addresses: MissionAddresses,
  number: number,
  link: NewLink,
): Promise<Anomaly> {
  return send(anomalyUrl(addresses, number, "/links"), "POST", link);
}
