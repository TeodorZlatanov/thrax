/** One archived or live value of the plotted Telemetry parameter. */
export type PlotSample = {
  timeMs: number;
  /** The engineering value; an enumerated state's number. */
  value: number;
};

/** A point in the plot's pixels, from its top left corner. */
export type PlotPoint = { x: number; y: number };

/** A labelled tick on one of the plot's axes, at its pixel position along that axis. */
export type PlotTick = { at: number; label: string };

/** Where the data is drawn inside the SVG, in pixels; the axes' labels sit outside it. */
export type PlotArea = { left: number; top: number; right: number; bottom: number };

/** Everything the plot draws, in pixels, decided without touching the DOM. */
export type PlotModel = {
  area: PlotArea;
  timeTicks: PlotTick[];
  valueTicks: PlotTick[];
  /** The line, one run per stretch of samples with no gap longer than `GAP_MS`. */
  runs: PlotPoint[][];
};

/** What the plot model needs. */
export type PlotInputs = {
  samples: readonly PlotSample[];
  /** The right edge of the window, normally now on the Sim Clock. */
  endMs: number;
  width: number;
  height: number;
  /** An enumerated parameter's states by number; its value axis is labelled with them. */
  states?: ReadonlyMap<number, string>;
};

/** The plot covers the 24 hours before now. */
export const WINDOW_MS = 24 * 3600 * 1000;
/** Samples further apart than this are on either side of a gap, and the line breaks there. */
export const GAP_MS = 5000;
/** Time ticks fall on the UTC hours divisible by 3. */
export const TIME_TICK_MS = 3 * 3600 * 1000;

const LABEL_CHAR_PX = 7;
const LABEL_GAP_PX = 8;
const TOP_PX = 8;
const RIGHT_PX = 8;
const BOTTOM_PX = 24;
const NICE_STEPS = [1, 2, 2.5, 5];

/** Decimal places that show a step exactly: 0.25 needs 2, 5 needs 0. */
function decimalsOf(step: number): number {
  for (let decimals = 0; decimals < 10; decimals++) {
    if (Math.abs(Math.round(step * 10 ** decimals) - step * 10 ** decimals) < 1e-9) return decimals;
  }
  return 10;
}

/**
 * Four or five round values covering `min` to `max`: the smallest step of 1, 2, 2.5 or 5 times a
 * power of ten that needs no more than five. A flat series is widened by 1 either side.
 */
export function niceTicks(min: number, max: number): number[] {
  const low = min === max ? min - 1 : min;
  const high = min === max ? max + 1 : max;
  const magnitude = 10 ** Math.floor(Math.log10((high - low) / 4));
  for (const scale of [magnitude / 10, magnitude, magnitude * 10]) {
    for (const nice of NICE_STEPS) {
      const step = nice * scale;
      const first = Math.floor(low / step + 1e-9);
      const last = Math.ceil(high / step - 1e-9);
      if (last - first + 1 <= 5) {
        const decimals = decimalsOf(step);
        return Array.from({ length: last - first + 1 }, (_, index) =>
          Number(((first + index) * step).toFixed(decimals)),
        );
      }
    }
  }
  throw new Error(`No nice ticks for ${min} to ${max}`);
}

/** The UTC hours divisible by 3 inside the window, from the left. */
export function timeTicksMs(startMs: number, endMs: number): number[] {
  const ticks: number[] = [];
  for (
    let tick = Math.ceil(startMs / TIME_TICK_MS) * TIME_TICK_MS;
    tick <= endMs;
    tick += TIME_TICK_MS
  ) {
    ticks.push(tick);
  }
  return ticks;
}

/** Split samples, oldest first, wherever two neighbours are more than `GAP_MS` apart. */
export function splitIntoRuns<T extends { timeMs: number }>(samples: readonly T[]): T[][] {
  const runs: T[][] = [];
  let run: T[] = [];
  for (const sample of samples) {
    const previous = run.at(-1);
    if (previous !== undefined && sample.timeMs - previous.timeMs > GAP_MS) {
      runs.push(run);
      run = [];
    }
    run.push(sample);
  }
  if (run.length > 0) runs.push(run);
  return runs;
}

function valueTickLabels(
  values: readonly number[],
  states: ReadonlyMap<number, string> | undefined,
): { value: number; label: string }[] {
  if (states !== undefined && states.size > 0) {
    return [...states.entries()]
      .sort(([a], [b]) => a - b)
      .map(([value, label]) => ({ value, label }));
  }
  if (values.length === 0) return [];
  const ticks = niceTicks(Math.min(...values), Math.max(...values));
  const decimals = Math.max(...ticks.map(decimalsOf));
  return ticks.map((value) => ({ value, label: value.toFixed(decimals) }));
}

/** Lay out the last 24 hours of one parameter in a `width` by `height` SVG. */
export function plotModel({ samples, endMs, width, height, states }: PlotInputs): PlotModel {
  const startMs = endMs - WINDOW_MS;
  const shown = samples.filter((sample) => sample.timeMs >= startMs && sample.timeMs <= endMs);
  const values = shown.map((sample) => sample.value);
  const labels = valueTickLabels(values, states);
  const widestLabel = Math.max(0, ...labels.map(({ label }) => label.length));
  const area: PlotArea = {
    left: widestLabel * LABEL_CHAR_PX + LABEL_GAP_PX,
    top: TOP_PX,
    right: width - RIGHT_PX,
    bottom: height - BOTTOM_PX,
  };

  const x = (timeMs: number) =>
    area.left + ((timeMs - startMs) / WINDOW_MS) * (area.right - area.left);
  const lowest = labels[0]?.value ?? 0;
  const highest = labels.at(-1)?.value ?? 1;
  // A single state has no span; it sits mid-height.
  const span = highest - lowest;
  const y = (value: number) =>
    span === 0
      ? (area.top + area.bottom) / 2
      : area.bottom - ((value - lowest) / span) * (area.bottom - area.top);

  return {
    area,
    timeTicks: timeTicksMs(startMs, endMs).map((tick) => ({
      at: x(tick),
      label: new Date(tick).toISOString().slice(11, 16),
    })),
    valueTicks: labels.map(({ value, label }) => ({ at: y(value), label })),
    runs: splitIntoRuns(shown).map((run) =>
      run.map((sample) => ({ x: x(sample.timeMs), y: y(sample.value) })),
    ),
  };
}

/** An SVG path through a run; a run of one sample is a zero-length segment its round cap shows. */
export function runPath(points: readonly PlotPoint[]): string {
  const [first, ...rest] = points;
  if (first === undefined) return "";
  const start = `M${first.x.toFixed(1)} ${first.y.toFixed(1)}`;
  if (rest.length === 0) return `${start}L${first.x.toFixed(1)} ${first.y.toFixed(1)}`;
  return start + rest.map((point) => `L${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join("");
}
