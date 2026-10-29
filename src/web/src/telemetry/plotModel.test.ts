import { describe, expect, it } from "vitest";

import { niceTicks, plotModel, runPath, splitIntoRuns, timeTicksMs, WINDOW_MS } from "./plotModel";

const NOW = Date.parse("2026-10-29T12:24:00Z");
const SIZE = { width: 800, height: 240 };

function samplesEverySecond(fromMs: number, count: number, value = 90) {
  return Array.from({ length: count }, (_, index) => ({ timeMs: fromMs + index * 1000, value }));
}

describe("the plot's runs", () => {
  it("keeps samples up to 5 s apart in one run", () => {
    const samples = [0, 1000, 2000, 7000].map((timeMs) => ({ timeMs, value: 1 }));

    expect(splitIntoRuns(samples)).toHaveLength(1);
  });

  it("breaks the line where two samples are more than 5 s apart", () => {
    const samples = [0, 1000, 6001, 7001].map((timeMs) => ({ timeMs, value: 1 }));

    expect(splitIntoRuns(samples).map((run) => run.map((sample) => sample.timeMs))).toEqual([
      [0, 1000],
      [6001, 7001],
    ]);
  });

  it("draws one run per pass, with nothing across the gap between them", () => {
    const firstPass = samplesEverySecond(NOW - 3 * 3600_000, 600);
    const secondPass = samplesEverySecond(NOW - 3600_000, 480);

    const model = plotModel({ samples: [...firstPass, ...secondPass], endMs: NOW, ...SIZE });

    expect(model.runs.map((run) => run.length)).toEqual([600, 480]);
  });

  it("leaves out samples older than 24 hours", () => {
    const samples = [
      { timeMs: NOW - WINDOW_MS - 1000, value: 1 },
      { timeMs: NOW - 1000, value: 2 },
    ];

    const model = plotModel({ samples, endMs: NOW, ...SIZE });

    expect(model.runs.flat()).toHaveLength(1);
  });

  it("puts the newest sample at the right edge and the oldest at the left", () => {
    const samples = [
      { timeMs: NOW - WINDOW_MS, value: 1 },
      { timeMs: NOW, value: 2 },
    ];

    const { area, runs } = plotModel({ samples, endMs: NOW, ...SIZE });

    expect(runs.flat().map((point) => point.x)).toEqual([area.left, area.right]);
  });

  it("draws a single sample as a dot", () => {
    expect(runPath([{ x: 10, y: 20 }])).toBe("M10.0 20.0L10.0 20.0");
  });
});

describe("the plot's time ticks", () => {
  it("falls every 3 hours on the UTC hours divisible by 3", () => {
    const ticks = timeTicksMs(NOW - WINDOW_MS, NOW).map((tick) =>
      new Date(tick).toISOString().slice(11, 16),
    );

    expect(ticks).toEqual(["15:00", "18:00", "21:00", "00:00", "03:00", "06:00", "09:00", "12:00"]);
  });

  it("labels them in UTC hours and minutes", () => {
    const model = plotModel({ samples: [], endMs: NOW, ...SIZE });

    expect(model.timeTicks[0]?.label).toBe("15:00");
  });
});

describe("the plot's value ticks", () => {
  it.each([
    [87.2, 91.4, [86, 88, 90, 92]],
    [0, 100, [0, 25, 50, 75, 100]],
    [15.1, 16.4, [15, 15.5, 16, 16.5]],
    [-0.97, 2.41, [-1, 0, 1, 2, 3]],
    [90, 90, [89, 89.5, 90, 90.5, 91]],
  ])("covers %d to %d with round values", (min, max, expected) => {
    const ticks = niceTicks(min, max);

    expect(ticks[0]).toBeLessThanOrEqual(min);
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(max);
    expect(ticks).toEqual(expected);
  });

  it.each([
    [0, 1],
    [87.2, 91.4],
    [12.1, 16.9],
    [0, 38.4],
    [-0.97, 2.41],
    [4000, 4321],
    [15_552_000, 15_639_000],
    [0.001, 0.004],
    [1, 4.9],
    [3, 3.3],
  ])("gives 4 or 5 ticks for %d to %d", (min, max) => {
    expect(niceTicks(min, max).length).toBeGreaterThanOrEqual(4);
    expect(niceTicks(min, max).length).toBeLessThanOrEqual(5);
  });

  it("labels each tick with the decimals its step needs", () => {
    const samples = [
      { timeMs: NOW - 2000, value: 15.1 },
      { timeMs: NOW - 1000, value: 16.4 },
    ];

    const model = plotModel({ samples, endMs: NOW, ...SIZE });

    expect(model.valueTicks.map((tick) => tick.label)).toEqual(["15.0", "15.5", "16.0", "16.5"]);
  });

  it("puts the lowest tick at the bottom of the area and the highest at the top", () => {
    const samples = [
      { timeMs: NOW - 2000, value: 0 },
      { timeMs: NOW - 1000, value: 100 },
    ];

    const { area, valueTicks } = plotModel({ samples, endMs: NOW, ...SIZE });

    expect(valueTicks[0]?.at).toBe(area.bottom);
    expect(valueTicks.at(-1)?.at).toBe(area.top);
  });

  it("labels an enumerated parameter's axis with its states", () => {
    const samples = [
      { timeMs: NOW - 2000, value: 0 },
      { timeMs: NOW - 1000, value: 1 },
    ];
    const states = new Map([
      [1, "ON"],
      [0, "OFF"],
    ]);

    const model = plotModel({ samples, states, endMs: NOW, ...SIZE });

    expect(model.valueTicks.map((tick) => tick.label)).toEqual(["OFF", "ON"]);
  });
});
