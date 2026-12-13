import type { MissionAddresses } from "../mission/missionAddresses";
import { type PlotSample, WINDOW_MS } from "./plotModel";
import { isRecord, stateNumber, type TelemetryValue } from "./yamcsApi";

/** One parameter's samples, oldest first, and the names of its enumerated states by number. */
export type ArchivedSeries = {
  samples: PlotSample[];
  states: ReadonlyMap<number, string>;
};

/** One page of Yamcs's archive answer, checked. */
export type ArchivePage = {
  samples: PlotSample[];
  states: Map<number, string>;
  /** Yamcs's continuation token, or null on the last page of the window. */
  next: string | null;
};

/** Yamcs refuses a larger page. */
export const ARCHIVE_PAGE_LIMIT = 1000;
/** A day at one packet a second is 87 pages; more means something is wrong. */
export const MAX_ARCHIVE_PAGES = 100;

function plotValue(entry: Record<string, unknown>): { value: number; state?: string } {
  const { engValue } = entry;
  if (!isRecord(engValue)) throw new Error("An archived sample has no engineering value");
  const state = stateNumber(entry);
  if (state !== null) return { value: state, state: String(engValue.stringValue) };
  for (const key of ["doubleValue", "floatValue", "uint32Value", "sint32Value"]) {
    const value = engValue[key];
    if (typeof value === "number") return { value };
  }
  for (const key of ["uint64Value", "sint64Value"]) {
    const value = engValue[key];
    if (typeof value === "string") return { value: Number(value) };
  }
  throw new Error(`An archived sample has an unplottable ${String(engValue.type)} value`);
}

/** Check one page of `GET /api/archive/{instance}/parameters/{name}`. */
export function parseArchivePage(body: unknown): ArchivePage {
  if (!isRecord(body)) throw new Error("Not an archive answer");
  const entries = body.parameter ?? [];
  if (!Array.isArray(entries)) throw new Error("The archive answer has no list of samples");
  const samples: PlotSample[] = [];
  const states = new Map<number, string>();
  for (const entry of entries) {
    if (!isRecord(entry)) throw new Error("An archived sample isn't an object");
    const timeMs = Date.parse(String(entry.generationTime));
    if (Number.isNaN(timeMs)) throw new Error("An archived sample has no generation time");
    const { value, state } = plotValue(entry);
    samples.push({ timeMs, value });
    if (state !== undefined) states.set(value, state);
  }
  const token = body.continuationToken;
  return { samples, states, next: typeof token === "string" && token !== "" ? token : null };
}

/**
 * The archive URL for one page of a parameter's raw values between two times, oldest first, in
 * any Yamcs instance: `spaceSystem` is its XTCE space system, BALKAN2, CATSAT or ESA. `source`
 * "replay" reads the pp table rather than the parameter archive, as an ESA week needs.
 */
export function parameterPageUrl(
  instance: string,
  spaceSystem: string,
  name: string,
  startMs: number,
  stopMs: number,
  next: string | null,
  source: "replay" | null = null,
): string {
  const query = new URLSearchParams({
    start: new Date(startMs).toISOString(),
    stop: new Date(stopMs).toISOString(),
    limit: String(ARCHIVE_PAGE_LIMIT),
    order: "asc",
  });
  if (next !== null) query.set("next", next);
  if (source !== null) query.set("source", source);
  return `/yamcs/api/archive/${instance}/parameters/${spaceSystem}/${encodeURIComponent(name)}?${query}`;
}

/** The archive URL for one page of BALKAN-2-SIM's `name` between two times, oldest first. */
export function archivePageUrl(
  addresses: MissionAddresses,
  name: string,
  startMs: number,
  stopMs: number,
  next: string | null,
): string {
  return parameterPageUrl(addresses.yamcsInstance, "BALKAN2", name, startMs, stopMs, next);
}

/**
 * Read every raw value of BALKAN-2-SIM's `name` between two times, page by page until Yamcs
 * gives no continuation token, which means the window is covered. `getJson` throws on a failed
 * request.
 */
export async function fetchArchivedSeries(
  addresses: MissionAddresses,
  name: string,
  startMs: number,
  stopMs: number,
  getJson: (url: string) => Promise<unknown>,
): Promise<ArchivedSeries> {
  return fetchSeries(
    name,
    (next) => archivePageUrl(addresses, name, startMs, stopMs, next),
    getJson,
  );
}

/** Read every page of `name` that `pageUrl` gives, following Yamcs's continuation tokens. */
export async function fetchSeries(
  name: string,
  pageUrl: (next: string | null) => string,
  getJson: (url: string) => Promise<unknown>,
): Promise<ArchivedSeries> {
  const samples: PlotSample[] = [];
  const states = new Map<number, string>();
  let next: string | null = null;
  for (let page = 0; page < MAX_ARCHIVE_PAGES; page++) {
    const answer = parseArchivePage(await getJson(pageUrl(next)));
    for (const sample of answer.samples) {
      // A recorded minute that also came down live is archived twice, with the same values.
      if (sample.timeMs !== samples.at(-1)?.timeMs) samples.push(sample);
    }
    for (const [value, state] of answer.states) states.set(value, state);
    next = answer.next;
    if (next === null) return { samples, states };
  }
  throw new Error(`${name} has more than ${MAX_ARCHIVE_PAGES} pages in the window`);
}

/**
 * The series a fresh read up to `stopMs` gives, with the live values the shown series gained after
 * `stopMs` while the read was under way, so a re-read never takes a value off the plot.
 */
export function mergeReread(
  fetched: ArchivedSeries,
  shown: ArchivedSeries,
  stopMs: number,
): ArchivedSeries {
  const last = fetched.samples.at(-1)?.timeMs ?? -Infinity;
  const newer = shown.samples.filter((sample) => sample.timeMs > Math.max(stopMs, last));
  if (newer.length === 0) return fetched;
  return {
    samples: [...fetched.samples, ...newer],
    states: new Map([...shown.states, ...fetched.states]),
  };
}

/** How often the plot reads the archive again while a station is in contact, for dumped values. */
export const REREAD_EVERY_MS = 15_000;

/**
 * When the plot should read the archive again: a key that changes every `REREAD_EVERY_MS` while a
 * station is in contact, once more when contact ends, for the last dumped values, and after each of
 * the Yamcs feed's `restarts`, for what it missed.
 */
export function rereadKey(inContact: boolean, nowMs: number, restarts: number): string {
  const when = inContact ? `contact ${Math.floor(nowMs / REREAD_EVERY_MS)}` : "between passes";
  return `${when} #${restarts}`;
}

/**
 * Add the newest live value to the series, if it is newer than the last sample, and drop the
 * samples older than 24 hours before `nowMs`. Returns the same series when nothing changed.
 */
export function appendLiveValue(
  series: ArchivedSeries,
  live: TelemetryValue,
  nowMs: number,
): ArchivedSeries {
  const last = series.samples.at(-1);
  if (last !== undefined && live.generationMs <= last.timeMs) return series;
  const value = typeof live.value === "number" ? live.value : live.stateNumber;
  if (value === undefined) return series;
  const states =
    typeof live.value === "string" && series.states.get(value) !== live.value
      ? new Map([...series.states, [value, live.value]])
      : series.states;
  const startMs = nowMs - WINDOW_MS;
  const kept = series.samples.filter((sample) => sample.timeMs >= startMs);
  return { samples: [...kept, { timeMs: live.generationMs, value }], states };
}
