import { describe, expect, it } from "vitest";

import { parsePassPlan, type PassPlan } from "./passPlanApi";
import { changeText, hourMarks, pointsRows, timelineRows } from "./passPlanView";
import { RECORDED_PLAN } from "./recordedPlan";

const plan = parsePassPlan(RECORDED_PLAN) as PassPlan;

describe("timelineRows", () => {
  it("places a Pass on the 24 hours, and stands Passes in view at once in lanes", () => {
    const [plana, svalbard] = timelineRows(plan, ["plana", "svalbard"]);
    expect(plana).toEqual({ stationId: "plana", lanes: 1, bars: [] });
    expect(svalbard.lanes).toBe(2);
    const [first, second] = svalbard.bars;
    expect([first.lane, second.lane]).toEqual([0, 1]);
    expect(first.whole.left).toBeCloseTo((60 / 1440) * 100);
    expect(first.whole.width).toBeCloseTo((10 / 1440) * 100);
  });

  it("fills only the part a station serves, and leads to the conflict", () => {
    const [{ bars }] = timelineRows(plan, ["svalbard"]);
    expect(bars[0].served[0].width).toBeCloseTo((4 / 1440) * 100);
    expect(bars.map((bar) => bar.conflictId)).toEqual(["one", "one"]);
  });
});

it("marks every two whole hours", () => {
  const marks = hourMarks(plan);
  expect(marks.map((mark) => mark.text).slice(0, 3)).toEqual(["12:00", "14:00", "16:00"]);
  expect(marks).toHaveLength(12);
});

it("says how a figure changed, and nothing when it didn't", () => {
  expect([changeText(308, 193), changeText(1.5, 1.9), changeText(4.8, 4.8)]).toEqual([
    "+115",
    "−0.4",
    null,
  ]);
});

it("shows points that add up to their totals", () => {
  const [conflict] = plan.conflicts;
  const rows = pointsRows(conflict);
  conflict.passes.forEach((pass, side) => {
    expect(rows.reduce((sum, row) => sum + row.points[side], 0)).toBeCloseTo(pass.points.total);
  });
});

it("refuses a plan of another shape", () => {
  expect(() => parsePassPlan({ kind: "plan" })).toThrow("ops sent");
  expect(() => parsePassPlan({ ...RECORDED_PLAN, conflicts: [{}] })).toThrow("ops sent");
});
