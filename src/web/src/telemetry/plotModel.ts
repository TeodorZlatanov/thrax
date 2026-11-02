/** One archived or live value of the plotted Telemetry parameter. */
export type PlotSample = {
  timeMs: number;
  /** The engineering value; an enumerated state's number. */
  value: number;
};

/** A point in the plot's pixels, from its top left corner. */
export type PlotPoint = { x: number; y: number };

/** A sample with its place in the plot's pixels. */
export type PlottedSample = PlotSample & PlotPoint;

/** One eclipse, from entry into the Earth's shadow to exit, in milliseconds. */
export type PlotEclipse = { entryMs: number; exitMs: number };

/** Yamcs's warning and alarm limits, as the chips name them: WARN and ALARM. */
export type LimitLevel = "warn" | "alarm";

/** One bound of a limit range: below `min` or above `max` the value is out of that limit. */
export type PlotLimit = { level: LimitLevel; value: number };

/** An eclipse stretch behind the line, clipped to the plot's area. */
export type EclipseBand = {
  left: number;
  right: number;
  /** Whether the band is wide enough for the moon icon at its top. */
  moon: boolean;
};

/** A limit drawn across the plot, labelled at its right end ("WARN 40%"). */
export type LimitLine = { level: LimitLevel; y: number; label: string };

/** What the readout says under the pointer or the keyboard. */
export type PlotReadout =
  | {
      kind: "sample";
      index: number;
      x: number;
      y: number;
      timeMs: number;
      value: number;
      /** An enumerated value's state, such as NOMINAL. */
      state?: string;
      sunlit: boolean;
    }
  | { kind: "gap"; x: number; timeMs: number };

/** A labelled tick on one of the plot's axes, at its pixel position along that axis. */
export type PlotTick = { at: number; label: string };

/** Where the data is drawn inside the SVG, in pixels; the axes' labels sit outside it. */
export type PlotArea = { left: number; top: number; right: number; bottom: number };

/** Everything the plot draws, in pixels, decided without touching the DOM. */
export type PlotModel = {
  area: PlotArea;
  timeTicks: PlotTick[];
  valueTicks: PlotTick[];
  /** The samples inside the window, oldest first; the keyboard moves through them. */
  samples: PlottedSample[];
  /** The line, one run per stretch of samples between gaps (`splitIntoRuns`). */
  runs: PlottedSample[][];
  bands: EclipseBand[];
  limits: LimitLine[];
  startMs: number;
  endMs: number;
  eclipses: readonly PlotEclipse[];
  states?: ReadonlyMap<number, string>;
};

/** What the plot model needs. */
export type PlotInputs = {
  samples: readonly PlotSample[];
  /** The left edge of the window; the 24 hours before `endMs` when not given. */
  startMs?: number;
  /** The right edge of the window, normally now on the Sim Clock. */
  endMs: number;
  width: number;
  height: number;
  /** An enumerated parameter's states by number; its value axis is labelled with them. */
  states?: ReadonlyMap<number, string>;
  eclipses?: readonly PlotEclipse[];
  /** The parameter's limits; an enumerated parameter's are ignored. */
  limits?: readonly PlotLimit[];
  /** The unit the limit labels carry. */
  unit?: string;
  /**
   * The times of the samples that start a run, when the caller has split the series itself: a
   * thinned series' steps are uneven, so it can't be split again by them.
   */
  runStarts?: ReadonlySet<number>;
};

/** The live plot covers the 24 hours before now. */
export const WINDOW_MS = 24 * 3600 * 1000;
/** Samples further apart than this are on either side of a gap, and the line breaks there. */
export const GAP_MS = 5000;
const MINUTE_MS = 60_000;
/** The tick steps a window can take, the smallest that keeps it to `MAX_TIME_TICKS` ticks. */
const TIME_TICK_STEPS_MS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440, 2880, 4320].map(
  (minutes) => minutes * MINUTE_MS,
);
const DAY_MS = 1440 * MINUTE_MS;
const MAX_TIME_TICKS = 8;

const LABEL_CHAR_PX = 7;
const LABEL_GAP_PX = 8;
const TOP_PX = 8;
const RIGHT_PX = 8;
const BOTTOM_PX = 24;
const NICE_STEPS = [1, 2, 2.5, 5];
const PADDING_FRACTION = 0.05;
const MIN_SPAN_FRACTION = 0.02;
/** The moon is 12 px; a narrower band would crowd it. */
const MOON_MIN_BAND_PX = 24;
/** The pointer reads a sample this close to it; further from every sample it is over a gap. */
const SNAP_PX = 4;

/** Decimal places that show a step exactly: 0.25 needs 2, 5 needs 0. */
function decimalsOf(step: number): number {
  for (let decimals = 0; decimals < 10; decimals++) {
    if (Math.abs(Math.round(step * 10 ** decimals) - step * 10 ** decimals) < 1e-9) return decimals;
  }
  return 10;
}

/**
 * Up to five round values inside `low` to `high`: the smallest step of 1, 2, 2.5 or 5 times a power
 * of ten that puts no more than five there.
 */
export function niceTicks(low: number, high: number): number[] {
  if (!(high > low)) throw new Error(`No nice ticks for ${low} to ${high}`);
  const magnitude = 10 ** Math.floor(Math.log10((high - low) / 4));
  for (const scale of [magnitude / 10, magnitude, magnitude * 10]) {
    for (const nice of NICE_STEPS) {
      const step = nice * scale;
      const first = Math.ceil(low / step - 1e-9);
      const last = Math.floor(high / step + 1e-9);
      if (last - first + 1 <= 5) {
        const decimals = decimalsOf(step);
        return Array.from({ length: last - first + 1 }, (_, index) =>
          Number(((first + index) * step).toFixed(decimals)),
        );
      }
    }
  }
  throw new Error(`No nice ticks for ${low} to ${high}`);
}

/** The value axis's range, from its bottom to its top. */
export type ValueDomain = { low: number; high: number };

/**
 * The value axis fitted to the data: its lowest to highest value, padded by 5% of that span either
 * side. A span under 2% of the values' size (a flat line) is widened to that, or to 1 around zero,
 * so a steady value sits mid-height on a readable scale.
 */
export function valueDomain(values: readonly number[]): ValueDomain {
  const min = Math.min(...values);
  const max = Math.max(...values);
  const size = Math.max(Math.abs(min), Math.abs(max));
  const minimumSpan = size === 0 ? 1 : size * MIN_SPAN_FRACTION;
  const span = Math.max(max - min, minimumSpan);
  const middle = (min + max) / 2;
  const padded = span * (1 + 2 * PADDING_FRACTION);
  return { low: middle - padded / 2, high: middle + padded / 2 };
}

/** The step between time ticks: 3 hours over a day, 10 minutes over an hour. */
export function timeTickStepMs(startMs: number, endMs: number): number {
  const span = endMs - startMs;
  return (
    TIME_TICK_STEPS_MS.find((step) => span / step <= MAX_TIME_TICKS) ??
    TIME_TICK_STEPS_MS[TIME_TICK_STEPS_MS.length - 1]
  );
}

/** Round UTC times inside the window, from the left, a tick step apart. */
export function timeTicksMs(startMs: number, endMs: number): number[] {
  const step = timeTickStepMs(startMs, endMs);
  const ticks: number[] = [];
  for (let tick = Math.ceil(startMs / step) * step; tick <= endMs; tick += step) {
    ticks.push(tick);
  }
  return ticks;
}

/**
 * A tick's label: its UTC time, or its day ("30 Oct") at midnight in a window longer than a day,
 * where a time alone would repeat.
 */
function timeTickLabel(tickMs: number, windowMs: number): string {
  const at = new Date(tickMs);
  if (windowMs <= DAY_MS || tickMs % DAY_MS !== 0) return at.toISOString().slice(11, 16);
  return `${at.getUTCDate()} ${at.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })}`;
}

/** How much longer than the steps beside it a step must be to be a gap. */
export const GAP_STEP_RATIO = 1.5;

/**
 * A step longer than this is always a gap. Housekeeping's longest step is 60 s, the Onboard store's
 * and the longest interval, so a one-minute step never breaks the line by this rule alone.
 */
export const ALWAYS_GAP_MS = 90_000;

/** Split samples, oldest first, before each sample whose time is in `starts`. */
function splitAt<T extends { timeMs: number }>(
  samples: readonly T[],
  starts: ReadonlySet<number>,
): T[][] {
  const runs: T[][] = [];
  for (const sample of samples) {
    if (runs.length === 0 || starts.has(sample.timeMs)) runs.push([]);
    runs[runs.length - 1].push(sample);
  }
  return runs;
}

/**
 * Split samples, oldest first, at each gap: a step longer than `GAP_MS` and over `GAP_STEP_RATIO`
 * times the longer step beside it, or any step longer than `ALWAYS_GAP_MS`. So Housekeeping every
 * 10 s in safe mode, or dumped every 60 s, draws as a line, while the time between passes, or
 * Frames lost in a pass, still breaks it, even around one dumped value alone.
 */
export function splitIntoRuns<T extends { timeMs: number }>(samples: readonly T[]): T[][] {
  const steps = samples.slice(1).map((sample, index) => sample.timeMs - samples[index].timeMs);
  const runs: T[][] = [];
  let run: T[] = [];
  samples.forEach((sample, index) => {
    const step = index > 0 ? steps[index - 1] : 0;
    const beside = Math.max(steps[index - 2] ?? 0, steps[index] ?? 0);
    const gap = step > ALWAYS_GAP_MS || (step > GAP_MS && step > GAP_STEP_RATIO * beside);
    if (index > 0 && gap) {
      runs.push(run);
      run = [];
    }
    run.push(sample);
  });
  if (run.length > 0) runs.push(run);
  return runs;
}

type ValueScale = { domain: ValueDomain; ticks: { value: number; label: string }[] };

/** An enumerated parameter's axis runs through its states; a number's is fitted to the data. */
function valueScale(
  values: readonly number[],
  states: ReadonlyMap<number, string> | undefined,
): ValueScale {
  if (states !== undefined && states.size > 0) {
    const ticks = [...states.entries()]
      .sort(([a], [b]) => a - b)
      .map(([value, label]) => ({ value, label }));
    return {
      domain: { low: ticks[0]?.value ?? 0, high: ticks.at(-1)?.value ?? 1 },
      ticks,
    };
  }
  if (values.length === 0) return { domain: { low: 0, high: 1 }, ticks: [] };
  const domain = valueDomain(values);
  const ticks = niceTicks(domain.low, domain.high);
  const decimals = Math.max(...ticks.map(decimalsOf));
  return { domain, ticks: ticks.map((value) => ({ value, label: value.toFixed(decimals) })) };
}

/** The eclipse bands inside the window, each clipped to it, oldest first. */
export function eclipseBands(
  eclipses: readonly PlotEclipse[],
  startMs: number,
  endMs: number,
  x: (timeMs: number) => number,
): EclipseBand[] {
  return eclipses
    .filter((eclipse) => eclipse.exitMs > startMs && eclipse.entryMs < endMs)
    .sort((a, b) => a.entryMs - b.entryMs)
    .map((eclipse) => {
      const left = x(Math.max(eclipse.entryMs, startMs));
      const right = x(Math.min(eclipse.exitMs, endMs));
      return { left, right, moon: right - left > MOON_MIN_BAND_PX };
    });
}

/** "WARN 40%", "ALARM 14.264 V": the level as the chips say it, the value and the unit. */
export function limitLabel(limit: PlotLimit, unit: string): string {
  const level = limit.level === "warn" ? "WARN" : "ALARM";
  const value = String(limit.value);
  if (unit === "%") return `${level} ${value}%`;
  return unit ? `${level} ${value} ${unit}` : `${level} ${value}`;
}

/** Lay out one parameter over its window, by default the last 24 hours, in a `width` × `height` SVG. */
export function plotModel({
  runStarts,
  samples,
  endMs,
  startMs = endMs - WINDOW_MS,
  width,
  height,
  states,
  eclipses = [],
  limits = [],
  unit = "",
}: PlotInputs): PlotModel {
  const shown = samples.filter((sample) => sample.timeMs >= startMs && sample.timeMs <= endMs);
  const enumerated = states !== undefined && states.size > 0;
  const drawnLimits = enumerated ? [] : limits;
  const values = shown.map((sample) => sample.value);
  const { domain, ticks: labels } = valueScale(values, states);
  const widestLabel = Math.max(0, ...labels.map(({ label }) => label.length));
  const area: PlotArea = {
    left: widestLabel * LABEL_CHAR_PX + LABEL_GAP_PX,
    top: TOP_PX,
    right: width - RIGHT_PX,
    bottom: height - BOTTOM_PX,
  };

  const x = (timeMs: number) =>
    area.left + ((timeMs - startMs) / (endMs - startMs)) * (area.right - area.left);
  // A single state has no span; it sits mid-height.
  const span = domain.high - domain.low;
  const y = (value: number) =>
    span === 0
      ? (area.top + area.bottom) / 2
      : area.bottom - ((value - domain.low) / span) * (area.bottom - area.top);
  const plotted = shown.map((sample) => ({ ...sample, x: x(sample.timeMs), y: y(sample.value) }));

  return {
    area,
    timeTicks: timeTicksMs(startMs, endMs).map((tick) => ({
      at: x(tick),
      label: timeTickLabel(tick, endMs - startMs),
    })),
    valueTicks: labels.map(({ value, label }) => ({ at: y(value), label })),
    samples: plotted,
    runs: runStarts === undefined ? splitIntoRuns(plotted) : splitAt(plotted, runStarts),
    bands: eclipseBands(eclipses, startMs, endMs, x),
    limits:
      values.length > 0
        ? drawnLimits
            .filter((limit) => limit.value >= domain.low && limit.value <= domain.high)
            .map((limit) => ({
              level: limit.level,
              y: y(limit.value),
              label: limitLabel(limit, unit),
            }))
        : [],
    startMs,
    endMs,
    eclipses,
    ...(enumerated ? { states } : {}),
  };
}

/** Whether the spacecraft was out of the Earth's shadow at `timeMs`. */
export function sunlitAt(eclipses: readonly PlotEclipse[], timeMs: number): boolean {
  return !eclipses.some((eclipse) => eclipse.entryMs <= timeMs && timeMs < eclipse.exitMs);
}

/** The readout on one sample, or null when there is no such sample. */
export function readoutAtSample(model: PlotModel, index: number): PlotReadout | null {
  const sample = model.samples[index];
  if (sample === undefined) return null;
  const state = model.states?.get(sample.value);
  return {
    kind: "sample",
    index,
    x: sample.x,
    y: sample.y,
    timeMs: sample.timeMs,
    value: sample.value,
    ...(state === undefined ? {} : { state }),
    sunlit: sunlitAt(model.eclipses, sample.timeMs),
  };
}

/** The index of the sample nearest `timeMs`, or -1 when there are none. */
export function nearestSampleIndex(model: PlotModel, timeMs: number): number {
  const { samples } = model;
  if (samples.length === 0) return -1;
  let low = 0;
  let high = samples.length - 1;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if ((samples[middle]?.timeMs ?? 0) < timeMs) low = middle + 1;
    else high = middle;
  }
  const before = samples[low - 1];
  const after = samples[low];
  if (before !== undefined && after !== undefined) {
    return timeMs - before.timeMs <= after.timeMs - timeMs ? low - 1 : low;
  }
  return low;
}

/**
 * The readout under the pointer at `x` pixels: the nearest sample when one is within 4 px, and
 * otherwise the gap the pointer is over. Null outside the plot's area.
 */
export function readoutAtX(model: PlotModel, x: number): PlotReadout | null {
  const { area, startMs } = model;
  if (x < area.left || x > area.right) return null;
  const timeMs = startMs + ((x - area.left) / (area.right - area.left)) * WINDOW_MS;
  const index = nearestSampleIndex(model, timeMs);
  const sample = model.samples[index];
  if (sample !== undefined && Math.abs(sample.x - x) <= SNAP_PX) {
    return readoutAtSample(model, index);
  }
  return { kind: "gap", x, timeMs };
}

/** The keys that move the keyboard's readout. */
export type PlotKey = "ArrowLeft" | "ArrowRight" | "Home" | "End";

/** Whether a key moves the plot's readout. */
export function isPlotKey(key: string): key is PlotKey {
  return key === "ArrowLeft" || key === "ArrowRight" || key === "Home" || key === "End";
}

/**
 * The sample a key moves the readout to among `count`: one either way, held at the ends, or the
 * first or the last. From no sample (-1), Left and Right start at the newest.
 */
export function stepSample(index: number, key: PlotKey, count: number): number {
  if (count === 0) return -1;
  const last = count - 1;
  switch (key) {
    case "Home":
      return 0;
    case "End":
      return last;
    case "ArrowLeft":
      return index < 0 ? last : Math.max(0, Math.min(index - 1, last));
    case "ArrowRight":
      return index < 0 ? last : Math.min(last, index + 1);
  }
}

/** An SVG path through a run; a run of one sample is a zero-length segment its round cap shows. */
export function runPath(points: readonly PlotPoint[]): string {
  const [first, ...rest] = points;
  if (first === undefined) return "";
  const start = `M${first.x.toFixed(1)} ${first.y.toFixed(1)}`;
  if (rest.length === 0) return `${start}L${first.x.toFixed(1)} ${first.y.toFixed(1)}`;
  return start + rest.map((point) => `L${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join("");
}
