import {
  eclipseBands,
  type EclipseBand,
  niceTicks,
  type PlotArea,
  type PlotEclipse,
  type PlotPoint,
  type PlotTick,
  runPath,
  timeTicksMs,
  WINDOW_MS,
} from "../telemetry/plotModel";
import type { MissionAddresses } from "../mission/missionAddresses";
import { isRecord } from "../telemetry/yamcsApi";

/** Yamcs's buckets over the 24 hours: one every 5 minutes, a few hundred points a series. */
export const POWER_BUCKETS = 288;

/** One of Yamcs's buckets: its start, and the mean of the values in it, or null when it is empty. */
export type PowerBucket = { timeMs: number; meanW: number | null };

/** The two series on the power card, from Yamcs's archive. */
export const GENERATED = "SA_P";
export const CONSUMED = "BUS_P";

/**
 * Yamcs's samples of one parameter over the 24 hours to `nowMs`, in `POWER_BUCKETS` buckets.
 * Whole minutes, so the address changes once a minute, not every second.
 */
export function powerSamplesUrl(addresses: MissionAddresses, name: string, nowMs: number): string {
  const stop = Math.floor(nowMs / 60_000) * 60_000;
  const start = new Date(stop - WINDOW_MS).toISOString();
  return (
    `/yamcs/api/archive/${addresses.yamcsInstance}/parameters/BALKAN2/${name}/samples` +
    `?start=${encodeURIComponent(start)}&stop=${encodeURIComponent(new Date(stop).toISOString())}` +
    `&count=${POWER_BUCKETS}`
  );
}

/** Check Yamcs's samples answer; a bucket with nothing archived in it has no mean. */
export function parsePowerSamples(body: unknown): PowerBucket[] {
  if (!isRecord(body) || Array.isArray(body)) throw new Error("Not a samples answer");
  const samples = body.sample ?? [];
  if (!Array.isArray(samples)) throw new Error("The samples answer has no samples");
  return samples.map((sample) => {
    if (!isRecord(sample)) throw new Error("A sample isn't an object");
    const timeMs = Date.parse(String(sample.time));
    if (Number.isNaN(timeMs)) throw new Error("A sample has no time");
    if (sample.n === 0 || sample.n === undefined) return { timeMs, meanW: null };
    if (typeof sample.avg !== "number") throw new Error("A sample has no mean");
    return { timeMs, meanW: sample.avg };
  });
}

/** One unbroken stretch of a series: its line, and for the generated series its filled area. */
export type PowerRun = { line: string; fill: string };

/** Everything the power card draws, in pixels. */
export type PowerChartModel = {
  area: PlotArea;
  timeTicks: PlotTick[];
  valueTicks: PlotTick[];
  bands: EclipseBand[];
  generated: PowerRun[];
  consumed: PowerRun[];
  /** Whether either series has any value in the 24 hours. */
  hasData: boolean;
};

/** What the power card needs. */
export type PowerChartInputs = {
  generated: readonly PowerBucket[];
  consumed: readonly PowerBucket[];
  eclipses: readonly PlotEclipse[];
  endMs: number;
  width: number;
  height: number;
};

const LEFT_PX = 32;
const TOP_PX = 8;
const RIGHT_PX = 8;
const BOTTOM_PX = 24;
/** The axis reaches at least the array's full output, so a dark day still reads in watts. */
const MIN_TOP_W = 40;

/** Split a series at each empty bucket: nothing archived there, so the line breaks. */
function runs(buckets: readonly PowerBucket[]): { timeMs: number; meanW: number }[][] {
  const found: { timeMs: number; meanW: number }[][] = [];
  let run: { timeMs: number; meanW: number }[] = [];
  for (const bucket of buckets) {
    if (bucket.meanW === null) {
      if (run.length > 0) found.push(run);
      run = [];
    } else {
      run.push({ timeMs: bucket.timeMs, meanW: bucket.meanW });
    }
  }
  if (run.length > 0) found.push(run);
  return found;
}

/** Lay out the last 24 hours of solar input against bus load in a `width` by `height` SVG. */
export function powerChartModel({
  generated,
  consumed,
  eclipses,
  endMs,
  width,
  height,
}: PowerChartInputs): PowerChartModel {
  const startMs = endMs - WINDOW_MS;
  const inWindow = (bucket: PowerBucket) => bucket.timeMs >= startMs && bucket.timeMs <= endMs;
  const shownGenerated = generated.filter(inWindow);
  const shownConsumed = consumed.filter(inWindow);
  const values = [...shownGenerated, ...shownConsumed]
    .map((bucket) => bucket.meanW)
    .filter((value) => value !== null);
  // The ticks fall inside the axis, so the axis reaches the highest value, not just a tick.
  const top = Math.max(MIN_TOP_W, ...values);
  const ticks = niceTicks(0, top);
  const area: PlotArea = {
    left: LEFT_PX,
    top: TOP_PX,
    right: width - RIGHT_PX,
    bottom: height - BOTTOM_PX,
  };
  const x = (timeMs: number) =>
    area.left + ((timeMs - startMs) / WINDOW_MS) * (area.right - area.left);
  const y = (watts: number) => area.bottom - (watts / top) * (area.bottom - area.top);
  const drawn = (buckets: readonly PowerBucket[]): PowerRun[] =>
    runs(buckets).map((run) => {
      const points: PlotPoint[] = run.map((bucket) => ({
        x: x(bucket.timeMs),
        y: y(bucket.meanW),
      }));
      const line = runPath(points);
      const first = points[0];
      const last = points.at(-1);
      const fill =
        first && last
          ? `${line}L${last.x.toFixed(1)} ${y(0).toFixed(1)}L${first.x.toFixed(1)} ${y(0).toFixed(1)}Z`
          : "";
      return { line, fill };
    });

  return {
    area,
    timeTicks: timeTicksMs(startMs, endMs).map((tick) => ({
      at: x(tick),
      label: new Date(tick).toISOString().slice(11, 16),
    })),
    valueTicks: ticks.map((value) => ({ at: y(value), label: String(value) })),
    bands: eclipseBands(eclipses, startMs, endMs, x),
    generated: drawn(shownGenerated),
    consumed: drawn(shownConsumed),
    hasData: values.length > 0,
  };
}
