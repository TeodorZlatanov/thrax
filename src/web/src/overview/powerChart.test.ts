import { describe, expect, it } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import {
  parsePowerSamples,
  powerChartModel,
  powerSamplesUrl,
  type PowerBucket,
} from "./powerChart";

// Three buckets of the real Yamcs's answer for SA_P on the Live Mission, 2026-10-29: two in a
// pass, in sunlight and in eclipse, and one between passes with nothing archived.
const ANSWER = {
  sample: [
    {
      avg: 38.4,
      min: 38.4,
      max: 38.4,
      n: 192,
      time: "2026-10-29T13:13:00Z",
      minTime: "2026-10-29T13:13:00.001Z",
      maxTime: "2026-10-29T13:13:00.001Z",
      firstTime: "2026-10-29T13:13:00.001Z",
      lastTime: "2026-10-29T13:16:11.001Z",
    },
    { n: 0, time: "2026-10-29T13:18:00Z" },
    {
      avg: 0.0,
      min: 0.0,
      max: 0.0,
      n: 35,
      time: "2026-10-29T13:43:00Z",
      minTime: "2026-10-29T13:47:25.001Z",
      maxTime: "2026-10-29T13:47:25.001Z",
      firstTime: "2026-10-29T13:47:25.001Z",
      lastTime: "2026-10-29T13:47:59.001Z",
    },
  ],
};

const NOW = Date.parse("2026-10-30T12:00:00Z");
const MINUTE = 60_000;

function buckets(...means: (number | null)[]): PowerBucket[] {
  // Five-minute buckets ending an hour before now.
  return means.map((meanW, index) => ({
    timeMs: NOW - 3_600_000 - (means.length - index) * 5 * MINUTE,
    meanW,
  }));
}

describe("the power card's samples", () => {
  it("takes each bucket's mean, and none where nothing was archived", () => {
    expect(parsePowerSamples(ANSWER)).toEqual([
      { timeMs: Date.parse("2026-10-29T13:13:00Z"), meanW: 38.4 },
      { timeMs: Date.parse("2026-10-29T13:18:00Z"), meanW: null },
      { timeMs: Date.parse("2026-10-29T13:43:00Z"), meanW: 0 },
    ]);
    expect(parsePowerSamples({})).toEqual([]);
  });

  it("refuses an answer that isn't Yamcs's samples", () => {
    expect(() => parsePowerSamples([])).toThrow("Not a samples answer");
    expect(() => parsePowerSamples({ sample: [{ n: 3, time: "2026-10-29T13:13:00Z" }] })).toThrow(
      "A sample has no mean",
    );
    expect(() => parsePowerSamples({ sample: [{ n: 0, time: "soon" }] })).toThrow("no time");
  });

  it("asks for 288 buckets over the 24 hours to the Sim Clock's minute", () => {
    expect(powerSamplesUrl(LIVE_ADDRESSES, "SA_P", NOW + 42_000)).toBe(
      "/yamcs/api/archive/thrax/parameters/BALKAN2/SA_P/samples" +
        "?start=2026-10-29T12%3A00%3A00.000Z&stop=2026-10-30T12%3A00%3A00.000Z&count=288",
    );
  });
});

describe("the power card's chart", () => {
  const layout = (generated: PowerBucket[], consumed: PowerBucket[], eclipses = []) =>
    powerChartModel({ generated, consumed, eclipses, endMs: NOW, width: 800, height: 260 });

  it("breaks each line where a bucket is empty", () => {
    const model = layout(buckets(38.4, 38.4, null, 0, 0), buckets(16.7, 16.7, null, 16.7, 16.7));
    expect(model.generated).toHaveLength(2);
    expect(model.consumed).toHaveLength(2);
    expect(model.hasData).toBe(true);
  });

  it("fills the generated series down to zero", () => {
    const model = layout(buckets(38.4, 38.4), []);
    const [run] = model.generated;
    expect(run?.fill.startsWith(run.line)).toBe(true);
    expect(run?.fill).toMatch(/Z$/);
    expect(model.area.bottom).toBe(236);
    expect(run?.fill).toContain(" 236.0L");
  });

  it("puts 0 W on the bottom and reaches at least the array's 40 W", () => {
    const model = layout(buckets(16.7), buckets(16.7));
    expect(model.valueTicks[0]).toEqual({ at: 236, label: "0" });
    expect(model.valueTicks.at(-1)?.label).toBe("40");
    expect(model.valueTicks.at(-1)?.at).toBeCloseTo(8);
  });

  it("shades the eclipses in the 24 hours", () => {
    const entryMs = NOW - 2 * 3_600_000;
    const model = powerChartModel({
      generated: buckets(38.4),
      consumed: [],
      eclipses: [{ entryMs, exitMs: entryMs + 35 * MINUTE }],
      endMs: NOW,
      width: 800,
      height: 260,
    });
    expect(model.bands).toHaveLength(1);
  });

  it("says when there is nothing to draw", () => {
    const model = layout(buckets(null, null), []);
    expect(model.hasData).toBe(false);
    expect(model.generated).toEqual([]);
  });
});
