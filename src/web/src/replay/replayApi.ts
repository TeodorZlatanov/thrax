import { parseTrack, type Track } from "../orbit/flightDynamicsApi";
import { isRecord } from "../telemetry/yamcsApi";
import { askThrax } from "../session/askThrax";

/** A SatNOGS station that heard a stretch, placed by its grid locator when it gave one. */
export type Station = {
  observer: string;
  latitude_deg: number | null;
  longitude_deg: number | null;
};

/** A kept stretch of CatSat's Frames (D32). */
export type Stretch = {
  id: string;
  fetched_at: string;
  start: string;
  end: string;
  frame_count: number;
  /** Why its fetch stopped before the end; null for a whole stretch. */
  partial_reason: string | null;
  /** CatSat's element set from CelesTrak; null when CelesTrak gave none. */
  element_set: Record<string, unknown> | null;
  /** When the element set was asked for again after the fetch; null when the fetch got it. */
  element_set_asked_at?: string | null;
  stations: Station[];
};

/** Where the current or last fetch is. */
export type FetchProgress = {
  state: "idle" | "fetching" | "kept" | "stopped";
  pages: number;
  frames: number;
  next_request_at: string | null;
  stretch_id: string | null;
  reason: string | null;
};

/** Whether the replay service has a SatNOGS token; never the token itself. */
export type ReplayStatus = { token_set: boolean };

export const REPLAY_URL = "/api/replay";

const isTextOrNull = (value: unknown) => value === null || typeof value === "string";

function isStretch(value: unknown): value is Stretch {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.fetched_at === "string" &&
    typeof value.start === "string" &&
    typeof value.end === "string" &&
    typeof value.frame_count === "number" &&
    isTextOrNull(value.partial_reason) &&
    (value.element_set === null || isRecord(value.element_set)) &&
    Array.isArray(value.stations)
  );
}

/** Check the replay service's answer for the kept stretches. */
export function parseStretches(body: unknown): Stretch[] {
  if (!Array.isArray(body) || !body.every(isStretch)) throw new Error("Not a list of stretches");
  return body;
}

/** Check the replay service's answer for the fetch's progress. */
export function parseFetchProgress(body: unknown): FetchProgress {
  if (
    !isRecord(body) ||
    !["idle", "fetching", "kept", "stopped"].includes(String(body.state)) ||
    typeof body.pages !== "number" ||
    typeof body.frames !== "number" ||
    !isTextOrNull(body.next_request_at) ||
    !isTextOrNull(body.reason)
  ) {
    throw new Error("Not a fetch's progress");
  }
  return body as FetchProgress;
}

/** Check the replay service's status. */
export function parseReplayStatus(body: unknown): ReplayStatus {
  if (!isRecord(body) || typeof body.token_set !== "boolean") throw new Error("Not the status");
  return { token_set: body.token_set };
}

/** Start fetching the last 2 weeks of CatSat; throws the service's reason when it refuses. */
export async function startFetch(): Promise<void> {
  const response = await askThrax(`${REPLAY_URL}/fetch`, { method: "POST" });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new Error(
      isRecord(body) && typeof body.detail === "string" ? body.detail : "Couldn't start the fetch.",
    );
  }
}

/** Delete a kept stretch. */
export async function deleteStretch(id: string): Promise<void> {
  const response = await askThrax(`${REPLAY_URL}/stretches/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  if (!response.ok) throw new Error("Couldn't delete the stretch. Try again.");
}

/** One SatNOGS observation of a stretch. */
export type Heard = {
  observation_id: number | null;
  observer: string;
  start: string;
  end: string;
  frames: number;
};

/** A stretch's timeline, and its Frames the database won't decode. */
export type Timeline = { heard: Heard[]; not_decoded: number; unreadable: number };

/** A CatSat stretch from SatNOGS, or a week of ESA-ADB Mission 2. */
export type ReplayKind = "catsat" | "esa";

/** Which Replay is open, or opening, and how far its Frames or values have gone to Yamcs. */
export type OpenProgress = {
  state: "none" | "opening" | "open" | "failed";
  kind: ReplayKind | null;
  /** The stretch's id, or the week's first day. */
  replay_id: string | null;
  /** Reading Mission 2's channels, or sending to Yamcs; `sent` counts either. */
  step?: "reading" | "sending" | null;
  sent: number;
  total: number;
  reason: string | null;
};

/** Check the replay service's answer for a stretch's timeline. */
export function parseTimeline(body: unknown): Timeline {
  if (
    !isRecord(body) ||
    !Array.isArray(body.heard) ||
    typeof body.not_decoded !== "number" ||
    typeof body.unreadable !== "number" ||
    !body.heard.every(
      (each) =>
        isRecord(each) &&
        typeof each.observer === "string" &&
        typeof each.start === "string" &&
        typeof each.end === "string" &&
        typeof each.frames === "number",
    )
  ) {
    throw new Error("Not a timeline");
  }
  return body as Timeline;
}

/** Check the replay service's answer for what is open. */
export function parseOpenProgress(body: unknown): OpenProgress {
  if (
    !isRecord(body) ||
    !["none", "opening", "open", "failed"].includes(String(body.state)) ||
    !(body.kind === null || body.kind === "catsat" || body.kind === "esa") ||
    !isTextOrNull(body.replay_id) ||
    typeof body.sent !== "number" ||
    typeof body.total !== "number"
  ) {
    throw new Error("Not what is open");
  }
  return body as OpenProgress;
}

/** Open a kept stretch; throws the service's reason when it refuses. */
export async function openStretch(id: string): Promise<void> {
  const response = await askThrax(`${REPLAY_URL}/stretches/${encodeURIComponent(id)}/open`, {
    method: "POST",
  });
  if (!response.ok) throw new Error("Couldn't open the stretch. Try again.");
}

/**
 * Where each kind of Replay is archived: its Yamcs instance, its XTCE space system, and where to
 * read it. An ESA week's values arrive in a burst the parameter archive can't take, so they are
 * read from the pp table.
 */
export const REPLAY_ARCHIVES: Record<
  ReplayKind,
  { instance: string; spaceSystem: string; source: "replay" | null }
> = {
  catsat: { instance: "thrax-replay", spaceSystem: "CATSAT", source: null },
  esa: { instance: "thrax-replay-esa", spaceSystem: "ESA", source: "replay" },
};

/** Where the open stretch's Replay is, as Yamcs's replay processor says; `none` with nothing open. */
export type Playhead = {
  state: "none" | "paused" | "playing" | "ended";
  at: string | null;
  speed: number;
};

/** The speeds a Replay plays at, times real time. */
export const SPEEDS = [1, 10, 60] as const;

/** Check the replay service's answer for the playhead. */
export function parsePlayhead(body: unknown): Playhead {
  if (
    !isRecord(body) ||
    !["none", "paused", "playing", "ended"].includes(String(body.state)) ||
    !isTextOrNull(body.at) ||
    typeof body.speed !== "number"
  ) {
    throw new Error("Not a playhead");
  }
  return body as Playhead;
}

/** Play, pause, change the speed or move the playhead; throws when the service refuses. */
export async function changePlayhead(change: {
  playing?: boolean;
  speed?: (typeof SPEEDS)[number];
  at?: string;
}): Promise<Playhead> {
  const response = await askThrax(`${REPLAY_URL}/playhead`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(change),
  });
  if (!response.ok) throw new Error("Yamcs didn't take that. Try again.");
  return parsePlayhead(await response.json());
}

/** A Frame by CatSat's onboard time, and when and by whom SatNOGS says it was heard. */
export type FrameAt = {
  onboard_at: string;
  received_at: string;
  observer: string;
  beacon_type: number;
};

/** Check the replay service's answer for the Frame at a moment: none before the first. */
export function parseFrameAt(body: unknown): { frame: FrameAt | null } {
  if (body === null) return { frame: null };
  if (
    !isRecord(body) ||
    typeof body.onboard_at !== "string" ||
    typeof body.received_at !== "string" ||
    typeof body.observer !== "string" ||
    typeof body.beacon_type !== "number"
  ) {
    throw new Error("Not a Frame");
  }
  return { frame: body as FrameAt };
}

/** The URL for the last Frame CatSat sent at or before `atIso`, in a kept stretch. */
export function frameAtUrl(stretchId: string, atIso: string): string {
  return `${REPLAY_URL}/stretches/${encodeURIComponent(stretchId)}/frame?at=${encodeURIComponent(atIso)}`;
}

/** The archive URL for a parameter's last value at or before `atMs`, in the Replay's instance. */
export function valueAtUrl(kind: ReplayKind, name: string, atMs: number): string {
  const query = new URLSearchParams({
    stop: new Date(atMs + 1).toISOString(),
    limit: "1",
    order: "desc",
  });
  const { instance, spaceSystem, source } = REPLAY_ARCHIVES[kind];
  if (source !== null) query.set("source", source);
  return `/yamcs/api/archive/${instance}/parameters/${spaceSystem}/${encodeURIComponent(name)}?${query}`;
}

/** CatSat around the playhead, from the stretch's element set, in the shape S1's globe reads. */
export type CatSatTrack = Omit<Track, "sim_clock_utc" | "offset_s"> & {
  position: { latitude_deg: number; longitude_deg: number; altitude_km: number };
  subsolar_latitude_deg: number;
  subsolar_longitude_deg: number;
};

/** A stretch kept without an element set: nothing to draw until CelesTrak gives one. */
export type NoOrbit = { kind: "no_orbit" };

/** Check the replay service's answer for CatSat's orbit around a moment. */
export function parseCatSatOrbit(body: unknown): CatSatTrack | NoOrbit {
  if (isRecord(body) && body.kind === "no_orbit") return { kind: "no_orbit" };
  parseTrack(body);
  const record = body as Record<string, unknown>;
  const position = record.position;
  if (
    !isRecord(position) ||
    !["latitude_deg", "longitude_deg", "altitude_km"].every((name) =>
      Number.isFinite(position[name]),
    ) ||
    !Number.isFinite(record.subsolar_latitude_deg) ||
    !Number.isFinite(record.subsolar_longitude_deg)
  ) {
    throw new Error("Not CatSat's orbit");
  }
  return body as CatSatTrack;
}

/** The URL for CatSat's orbit around `atIso`, from a kept stretch's element set. */
export function orbitUrl(stretchId: string, atIso: string): string {
  return `${REPLAY_URL}/stretches/${encodeURIComponent(stretchId)}/orbit?at=${encodeURIComponent(atIso)}`;
}

/** Ask CelesTrak again for a stretch kept without an element set; throws the reason it fails. */
export async function askCelesTrakAgain(stretchId: string): Promise<void> {
  const response = await askThrax(
    `${REPLAY_URL}/stretches/${encodeURIComponent(stretchId)}/element-set`,
    { method: "POST" },
  );
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new Error(
      isRecord(body) && typeof body.detail === "string"
        ? body.detail
        : "CelesTrak didn't answer. Try again.",
    );
  }
}

/** Whether ESA-ADB Mission 2 is there and trusted, and its weeks by their Mondays. */
export type EsaState = {
  state: "missing" | "checking" | "refused" | "ready";
  reason: string | null;
  weeks: string[];
};

/** Check the replay service's answer for Mission 2's state. */
export function parseEsaState(body: unknown): EsaState {
  if (
    !isRecord(body) ||
    !["missing", "checking", "refused", "ready"].includes(String(body.state)) ||
    !isTextOrNull(body.reason) ||
    !Array.isArray(body.weeks) ||
    !body.weeks.every((each) => typeof each === "string")
  ) {
    throw new Error("Not Mission 2's state");
  }
  return body as EsaState;
}

/** Open a Mission 2 week by its Monday; throws when the service refuses. */
export async function openWeek(week: string): Promise<void> {
  const response = await askThrax(`${REPLAY_URL}/esa/weeks/${encodeURIComponent(week)}/open`, {
    method: "POST",
  });
  if (!response.ok) throw new Error("Couldn't open the week. Try again.");
}

/** One of the Operator's marks on an ESA week: an interval, a channel or any, and a note. */
export type Mark = {
  id: number;
  start: string;
  end: string;
  channel: number | null;
  note: string;
  created_at: string;
  edited_at: string | null;
  /** Whether it overlaps an Anomaly or a Rare Event, once the week is revealed; null before. */
  hit?: boolean | null;
};

/** One of ESA's labels as revealed: found when a mark overlaps it; null for a gap, not counted. */
export type RevealedLabel = {
  id: string;
  category: "Anomaly" | "Rare Event" | "Communication Gap";
  channel: number | null;
  start: string;
  end: string;
  found: boolean | null;
};

/** A revealed week's score, counted by ESA's ID. */
export type Score = { found: number; of: number; false_marks: number };

/** An ESA week's marks, and once it is revealed, ESA's labels and the score. */
export type ReplayWeek = {
  week_start: string;
  marks: Mark[];
  revealed: { revealed_at: string; labels: RevealedLabel[]; score: Score } | null;
};

/** A week with marks or a Reveal, as the week picker shows it. */
export type WeekSummary = {
  week_start: string;
  marks: number;
  revealed_at: string | null;
  score: Score | null;
};

const OPS_WEEKS_URL = "/api/ops/replay-weeks";

/** The ops URL for a week's marks. */
export function replayWeekUrl(week: string): string {
  return `${OPS_WEEKS_URL}/${encodeURIComponent(week)}`;
}

/** Check ops's answer for a week's marks. */
export function parseReplayWeek(body: unknown): ReplayWeek {
  if (
    !isRecord(body) ||
    typeof body.week_start !== "string" ||
    !(body.revealed === null || (isRecord(body.revealed) && Array.isArray(body.revealed.labels))) ||
    !Array.isArray(body.marks) ||
    !body.marks.every(
      (each) =>
        isRecord(each) &&
        typeof each.id === "number" &&
        typeof each.start === "string" &&
        typeof each.end === "string" &&
        (each.channel === null || typeof each.channel === "number") &&
        typeof each.note === "string",
    )
  ) {
    throw new Error("Not a week's marks");
  }
  return body as ReplayWeek;
}

/** A mark as the form sends it. */
export type MarkDraft = { start: string; end: string; channel: number | null; note: string };

async function sendMark(url: string, method: string, mark?: MarkDraft): Promise<void> {
  const response = await askThrax(url, {
    method,
    headers: mark === undefined ? undefined : { "content-type": "application/json" },
    body: mark === undefined ? undefined : JSON.stringify(mark),
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new Error(
      isRecord(body) && typeof body.detail === "string"
        ? body.detail
        : "Couldn't keep the mark. Try again.",
    );
  }
}

/** Keep a new mark on a week. */
export function addMark(week: string, mark: MarkDraft): Promise<void> {
  return sendMark(`${replayWeekUrl(week)}/marks`, "POST", mark);
}

/** Change a kept mark. */
export function editMark(week: string, id: number, mark: MarkDraft): Promise<void> {
  return sendMark(`${replayWeekUrl(week)}/marks/${id}`, "PUT", mark);
}

/** Remove a kept mark. */
export function removeMark(week: string, id: number): Promise<void> {
  return sendMark(`${replayWeekUrl(week)}/marks/${id}`, "DELETE");
}

/** Check ops's list of weeks with marks or a Reveal. */
export function parseWeekSummaries(body: unknown): WeekSummary[] {
  if (
    !Array.isArray(body) ||
    !body.every(
      (each) =>
        isRecord(each) &&
        typeof each.week_start === "string" &&
        typeof each.marks === "number" &&
        isTextOrNull(each.revealed_at),
    )
  ) {
    throw new Error("Not the marked weeks");
  }
  return body as WeekSummary[];
}

/** The ops URL for the weeks with marks or a Reveal. */
export const WEEK_SUMMARIES_URL = OPS_WEEKS_URL;

/** Reveal a week, for good; throws ops's reason when it refuses. */
export function revealWeek(week: string): Promise<void> {
  return sendMark(`${replayWeekUrl(week)}/reveal`, "POST");
}
