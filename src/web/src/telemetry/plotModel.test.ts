import { describe, expect, it } from "vitest";

import {
  niceTicks,
  plotModel,
  readoutAtSample,
  readoutAtX,
  runPath,
  splitIntoRuns,
  stepSample,
  timeTicksMs,
  timeTickStepMs,
  valueDomain,
  WINDOW_MS,
} from "./plotModel";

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

  it("keeps safe mode's Housekeeping every 10 s in one run, across the change from 1 s", () => {
    const samples = [0, 1000, 2000, 12_000, 22_000, 32_000].map((timeMs) => ({ timeMs, value: 1 }));

    expect(splitIntoRuns(samples)).toHaveLength(1);
  });

  it("draws dumped values every 60 s as a line, beside a pass's values every second", () => {
    const dumped = [0, 60_000, 120_000, 180_000];
    const pass = [181_000, 182_000, 183_000];
    const samples = [...dumped, ...pass].map((timeMs) => ({ timeMs, value: 1 }));

    expect(splitIntoRuns(samples)).toHaveLength(1);
  });

  it("breaks around one dumped value alone between two long gaps", () => {
    const samples = [0, 1000, 3_600_000, 7_200_000, 7_201_000].map((timeMs) => ({
      timeMs,
      value: 1,
    }));

    expect(splitIntoRuns(samples).map((run) => run.length)).toEqual([2, 1, 2]);
  });

  it("breaks dumped values where a minute is missing", () => {
    const samples = [0, 60_000, 180_000, 240_000].map((timeMs) => ({ timeMs, value: 1 }));

    expect(splitIntoRuns(samples).map((run) => run.length)).toEqual([2, 2]);
  });

  it("still breaks a 10 s stream at the gap between passes", () => {
    const samples = [0, 10_000, 20_000, 5_400_000, 5_410_000].map((timeMs) => ({
      timeMs,
      value: 1,
    }));

    expect(splitIntoRuns(samples).map((run) => run.length)).toEqual([3, 2]);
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
    [86.99, 91.61, [87, 88, 89, 90, 91]],
    [-5, 105, [0, 25, 50, 75, 100]],
    [15.035, 16.465, [15.25, 15.5, 15.75, 16, 16.25]],
    [-1.139, 2.579, [-1, 0, 1, 2]],
    [89, 91, [89, 89.5, 90, 90.5, 91]],
  ])("puts round values inside %d to %d", (low, high, expected) => {
    expect(niceTicks(low, high)).toEqual(expected);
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
  ])("gives 2 to 5 ticks for %d to %d, all inside it", (low, high) => {
    const ticks = niceTicks(low, high);

    expect(ticks.length).toBeGreaterThanOrEqual(2);
    expect(ticks.length).toBeLessThanOrEqual(5);
    expect(ticks[0]).toBeGreaterThanOrEqual(low);
    expect(ticks.at(-1)).toBeLessThanOrEqual(high);
  });

  it("labels each tick with the decimals its step needs", () => {
    const samples = [
      { timeMs: NOW - 2000, value: 15.1 },
      { timeMs: NOW - 1000, value: 16.4 },
    ];

    const model = plotModel({ samples, endMs: NOW, ...SIZE });

    expect(model.valueTicks.map((tick) => tick.label)).toEqual([
      "15.25",
      "15.50",
      "15.75",
      "16.00",
      "16.25",
    ]);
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

describe("the plot's value axis", () => {
  it("fits the data with 5% of its span either side", () => {
    expect(valueDomain([91, 100])).toEqual({ low: 90.55, high: 100.45 });
  });

  it("widens a flat line to 2% of its value, centred on it", () => {
    const { low, high } = valueDomain([100, 100]);

    expect(low).toBeCloseTo(98.9);
    expect(high).toBeCloseTo(101.1);
  });

  it("widens a flat line at zero to 1", () => {
    expect(valueDomain([0])).toEqual({ low: -0.55, high: 0.55 });
  });

  it("spreads a 9% eclipse drop in charge over most of the area's height", () => {
    const samples = [
      { timeMs: NOW - 3000, value: 100 },
      { timeMs: NOW - 2000, value: 91 },
      { timeMs: NOW - 1000, value: 100 },
    ];

    const { area, samples: plotted } = plotModel({ samples, endMs: NOW, ...SIZE });
    const drop = (plotted[1]?.y ?? 0) - (plotted[0]?.y ?? 0);

    expect(drop / (area.bottom - area.top)).toBeGreaterThan(0.9);
  });

  it("keeps every sample inside the area", () => {
    const samples = [
      { timeMs: NOW - 2000, value: 0 },
      { timeMs: NOW - 1000, value: 100 },
    ];

    const { area, samples: plotted } = plotModel({ samples, endMs: NOW, ...SIZE });

    for (const sample of plotted) {
      expect(sample.y).toBeGreaterThan(area.top);
      expect(sample.y).toBeLessThan(area.bottom);
    }
  });
});

const MINUTE = 60_000;

describe("the plot's eclipse bands", () => {
  it("clips a band to the window at either edge", () => {
    const eclipses = [
      { entryMs: NOW - WINDOW_MS - 10 * MINUTE, exitMs: NOW - WINDOW_MS + 25 * MINUTE },
      { entryMs: NOW - 10 * MINUTE, exitMs: NOW + 25 * MINUTE },
    ];

    const { area, bands } = plotModel({ samples: [], eclipses, endMs: NOW, ...SIZE });

    expect(bands[0]?.left).toBe(area.left);
    expect(bands[1]?.right).toBe(area.right);
  });

  it("leaves out an eclipse wholly outside the window", () => {
    const eclipses = [
      { entryMs: NOW - WINDOW_MS - 50 * MINUTE, exitMs: NOW - WINDOW_MS - 15 * MINUTE },
      { entryMs: NOW + 5 * MINUTE, exitMs: NOW + 40 * MINUTE },
    ];

    expect(plotModel({ samples: [], eclipses, endMs: NOW, ...SIZE }).bands).toEqual([]);
  });

  it("puts the moon only on a band wider than 24 px", () => {
    const eclipses = [
      { entryMs: NOW - 5 * 3600_000, exitMs: NOW - 5 * 3600_000 + 35 * MINUTE },
      { entryMs: NOW - 5 * MINUTE, exitMs: NOW + 30 * MINUTE },
    ];

    // A 35-minute eclipse is about 20 px at 800 px wide, and 38 px at 1600.
    const { bands } = plotModel({ samples: [], eclipses, endMs: NOW, width: 1600, height: 240 });

    expect(bands.map((band) => band.moon)).toEqual([true, false]);
    expect((bands[0]?.right ?? 0) - (bands[0]?.left ?? 0)).toBeGreaterThan(24);
    expect((bands[1]?.right ?? 0) - (bands[1]?.left ?? 0)).toBeLessThan(24);
  });
});

describe("the plot's limit lines", () => {
  const limits = [
    { level: "warn", value: 40 },
    { level: "alarm", value: 20 },
  ] as const;
  const deepDischarge = [
    { timeMs: NOW - 2000, value: 15 },
    { timeMs: NOW - 1000, value: 95 },
  ];
  const charge = [
    { timeMs: NOW - 2000, value: 87.2 },
    { timeMs: NOW - 1000, value: 91.4 },
  ];

  it("draws each limit labelled with its level, value and unit", () => {
    const model = plotModel({ samples: deepDischarge, limits, unit: "%", endMs: NOW, ...SIZE });

    expect(model.limits.map((line) => [line.level, line.label])).toEqual([
      ["warn", "WARN 40%"],
      ["alarm", "ALARM 20%"],
    ]);
  });

  it("draws a limit inside the area when the data reaches near it", () => {
    const { area, limits: lines } = plotModel({
      samples: deepDischarge,
      limits,
      endMs: NOW,
      ...SIZE,
    });

    for (const line of lines) {
      expect(line.y).toBeGreaterThanOrEqual(area.top);
      expect(line.y).toBeLessThanOrEqual(area.bottom);
    }
  });

  it("leaves out a limit outside the value axis instead of stretching it", () => {
    const halfway = [{ level: "warn", value: 50 }, ...limits] as const;

    const model = plotModel({ samples: charge, limits: halfway, endMs: NOW, ...SIZE });

    expect(model.limits).toEqual([]);
    expect(model.valueTicks[0]?.label).toBe("87");
  });

  it("labels a unit other than % after a space", () => {
    const battery = [
      { timeMs: NOW - 2000, value: 14.1 },
      { timeMs: NOW - 1000, value: 14.4 },
    ];
    const voltage = [{ level: "alarm", value: 14.264 }] as const;

    const model = plotModel({ samples: battery, limits: voltage, unit: "V", endMs: NOW, ...SIZE });

    expect(model.limits[0]?.label).toBe("ALARM 14.264 V");
  });

  it("draws none for an enumerated parameter", () => {
    const states = new Map([[1, "NOMINAL"]]);
    const mode = [{ timeMs: NOW - 1000, value: 1 }];

    expect(plotModel({ samples: mode, states, limits, endMs: NOW, ...SIZE }).limits).toEqual([]);
  });
});

describe("the plot's readout", () => {
  const firstPass = samplesEverySecond(NOW - 3 * 3600_000, 600, 80);
  const secondPass = samplesEverySecond(NOW - 3600_000, 480, 70);
  const inShadow = { entryMs: NOW - 3600_000 + 60_000, exitMs: NOW - 3600_000 + 30 * MINUTE };
  const model = plotModel({
    samples: [...firstPass, ...secondPass],
    eclipses: [inShadow],
    endMs: NOW,
    ...SIZE,
  });

  it("gives a sample's time and value, sunlit outside an eclipse", () => {
    expect(readoutAtSample(model, 10)).toMatchObject({
      kind: "sample",
      timeMs: NOW - 3 * 3600_000 + 10_000,
      value: 80,
      sunlit: true,
    });
  });

  it("says Eclipse for a sample in the Earth's shadow", () => {
    expect(readoutAtSample(model, 600 + 120)).toMatchObject({ value: 70, sunlit: false });
  });

  it("reads the sample nearest the pointer", () => {
    const sample = model.samples[700];

    expect(readoutAtX(model, (sample?.x ?? 0) + 1)).toMatchObject({ kind: "sample" });
  });

  it("is over a gap between passes, with the pointer's time", () => {
    const between = NOW - 2 * 3600_000;
    const x =
      model.area.left +
      ((between - model.startMs) / WINDOW_MS) * (model.area.right - model.area.left);

    const readout = readoutAtX(model, x);

    expect(readout?.kind).toBe("gap");
    expect(Math.abs((readout?.timeMs ?? 0) - between)).toBeLessThan(1);
  });

  it("is over a gap before the first sample and after the last", () => {
    expect(readoutAtX(model, model.area.left)?.kind).toBe("gap");
    expect(readoutAtX(model, model.area.right)?.kind).toBe("gap");
  });

  it("is nothing outside the plot's area", () => {
    expect(readoutAtX(model, model.area.left - 1)).toBeNull();
  });

  it("gives an enumerated sample's state", () => {
    const states = new Map([[1, "NOMINAL"]]);
    const mode = plotModel({
      samples: [{ timeMs: NOW - 1000, value: 1 }],
      states,
      endMs: NOW,
      ...SIZE,
    });

    expect(readoutAtSample(mode, 0)).toMatchObject({ value: 1, state: "NOMINAL" });
  });
});

describe("the plot's keyboard", () => {
  it("moves one sample with Left and Right", () => {
    expect(stepSample(5, "ArrowLeft", 10)).toBe(4);
    expect(stepSample(5, "ArrowRight", 10)).toBe(6);
  });

  it("goes to the ends with Home and End", () => {
    expect(stepSample(5, "Home", 10)).toBe(0);
    expect(stepSample(5, "End", 10)).toBe(9);
  });

  it("holds at the ends", () => {
    expect(stepSample(0, "ArrowLeft", 10)).toBe(0);
    expect(stepSample(9, "ArrowRight", 10)).toBe(9);
  });

  it("starts at the newest sample", () => {
    expect(stepSample(-1, "ArrowLeft", 10)).toBe(9);
    expect(stepSample(-1, "ArrowRight", 10)).toBe(9);
  });

  it("goes nowhere with no samples", () => {
    expect(stepSample(-1, "End", 0)).toBe(-1);
  });
});

describe("the plot over a chosen window", () => {
  const start = Date.parse("2026-10-30T03:10:00Z");
  const end = Date.parse("2026-10-30T04:10:00Z");

  it("spans the window from its left edge to its right", () => {
    const samples = [start - 60_000, start, start + 30 * 60_000, end, end + 60_000].map(
      (timeMs) => ({ timeMs, value: 50 }),
    );
    const model = plotModel({ samples, startMs: start, endMs: end, ...SIZE });

    expect([model.startMs, model.endMs]).toEqual([start, end]);
    expect(model.samples.map((sample) => sample.timeMs)).toEqual([start, start + 30 * 60_000, end]);
    expect(model.samples[0].x).toBeCloseTo(model.area.left);
    expect(model.samples[1].x).toBeCloseTo((model.area.left + model.area.right) / 2);
    expect(model.samples[2].x).toBeCloseTo(model.area.right);
  });

  it("ticks an hour every 10 minutes, and a day every 3 hours", () => {
    const model = plotModel({ samples: [], startMs: start, endMs: end, ...SIZE });

    expect(model.timeTicks.map((tick) => tick.label)).toEqual([
      "03:10",
      "03:20",
      "03:30",
      "03:40",
      "03:50",
      "04:00",
      "04:10",
    ]);
    expect(timeTickStepMs(NOW - WINDOW_MS, NOW)).toBe(3 * 3600 * 1000);
  });

  it("clips the eclipse bands to the window", () => {
    const eclipses = [{ entryMs: start - 10 * 60_000, exitMs: start + 20 * 60_000 }];
    const model = plotModel({ samples: [], startMs: start, endMs: end, eclipses, ...SIZE });

    expect(model.bands).toHaveLength(1);
    expect(model.bands[0].left).toBeCloseTo(model.area.left);
    expect(model.bands[0].right).toBeCloseTo(
      model.area.left + (model.area.right - model.area.left) / 3,
    );
  });
});

describe("time ticks over days", () => {
  it("steps by days over a two-week window, labelled with the day, at most eight", () => {
    const start = Date.parse("2026-10-18T18:00:00Z");
    const end = Date.parse("2026-11-01T18:00:00Z");

    const model = plotModel({ samples: [], startMs: start, endMs: end, width: 800, height: 120 });

    expect(model.timeTicks.length).toBeLessThanOrEqual(8);
    // Two-day steps fall on whole steps since 1970, as every step does: the even days.
    expect(model.timeTicks.map((tick) => tick.label)).toEqual([
      "20 Oct",
      "22 Oct",
      "24 Oct",
      "26 Oct",
      "28 Oct",
      "30 Oct",
      "1 Nov",
    ]);
  });
});

describe("time ticks over a few days", () => {
  it("names the day at midnight, and the time between", () => {
    const start = Date.parse("2026-10-30T00:00:00Z");
    const end = Date.parse("2026-11-01T19:00:00Z");

    const model = plotModel({ samples: [], startMs: start, endMs: end, width: 800, height: 120 });

    expect(model.timeTicks.map((tick) => tick.label)).toEqual([
      "30 Oct",
      "12:00",
      "31 Oct",
      "12:00",
      "1 Nov",
      "12:00",
    ]);
  });
});
