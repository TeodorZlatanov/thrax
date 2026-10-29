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

/** The archive URL for one page of `name`'s raw values between two times, oldest first. */
export function archivePageUrl(
  name: string,
  startMs: number,
  stopMs: number,
  next: string | null,
): string {
  const query = new URLSearchParams({
    start: new Date(startMs).toISOString(),
    stop: new Date(stopMs).toISOString(),
    limit: String(ARCHIVE_PAGE_LIMIT),
    order: "asc",
  });
  if (next !== null) query.set("next", next);
  return `/yamcs/api/archive/thrax/parameters/BALKAN2/${encodeURIComponent(name)}?${query}`;
}

/**
 * Read every raw value of `name` between two times, page by page until Yamcs gives no
 * continuation token, which means the window is covered. `getJson` throws on a failed request.
 */
export async function fetchArchivedSeries(
  name: string,
  startMs: number,
  stopMs: number,
  getJson: (url: string) => Promise<unknown>,
): Promise<ArchivedSeries> {
  const samples: PlotSample[] = [];
  const states = new Map<number, string>();
  let next: string | null = null;
  for (let page = 0; page < MAX_ARCHIVE_PAGES; page++) {
    const answer = parseArchivePage(await getJson(archivePageUrl(name, startMs, stopMs, next)));
    samples.push(...answer.samples);
    for (const [value, state] of answer.states) states.set(value, state);
    next = answer.next;
    if (next === null) return { samples, states };
  }
  throw new Error(`${name} has more than ${MAX_ARCHIVE_PAGES} pages in the window`);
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
