import { describe, expect, it } from "vitest";

import { limitState, parseBatchGet } from "./yamcsApi";

const ANSWER = {
  value: [
    {
      id: { name: "/BALKAN2/BAT_SOC" },
      engValue: { type: "DOUBLE", doubleValue: 35.5 },
      generationTime: "2026-10-29T08:18:26.001Z",
      monitoringResult: "WARNING",
      alarmRange: [
        { level: "WARNING", minInclusive: 40 },
        { level: "CRITICAL", minInclusive: 20 },
      ],
    },
    {
      id: { name: "/BALKAN2/OBC_MODE" },
      rawValue: { type: "UINT32", uint32Value: 1 },
      engValue: { type: "ENUMERATED", stringValue: "NOMINAL", sint64Value: "1" },
      generationTime: "2026-10-29T08:18:26.001Z",
    },
    {
      id: { name: "/BALKAN2/HK_COUNT" },
      engValue: { type: "UINT32", uint32Value: 483 },
      generationTime: "2026-10-29T08:18:26.001Z",
    },
    { id: { name: "/BALKAN2/TX_POWER" } },
  ],
};

describe("Yamcs's batch get", () => {
  it("reads each value with its time, limit state and limit bands", () => {
    const snapshot = parseBatchGet(ANSWER);

    expect(snapshot.BAT_SOC).toEqual({
      value: 35.5,
      generationMs: Date.parse("2026-10-29T08:18:26.001Z"),
      limit: "warn",
      warning: { min: 40 },
      alarm: { min: 20 },
    });
    expect(snapshot.OBC_MODE.value).toBe("NOMINAL");
    expect(snapshot.OBC_MODE.limit).toBe("none");
    expect(snapshot.OBC_MODE.stateNumber).toBe(1);
    expect(snapshot.HK_COUNT.value).toBe(483);
  });

  it("leaves out a parameter Yamcs has no value for", () => {
    expect(parseBatchGet(ANSWER).TX_POWER).toBeUndefined();
    expect(parseBatchGet({})).toEqual({});
  });

  it("refuses an answer that isn't one", () => {
    expect(() => parseBatchGet("nope")).toThrow();
    expect(() => parseBatchGet({ value: "nope" })).toThrow();
  });
});

describe("limit states", () => {
  it.each([
    ["IN_LIMITS", "ok"],
    ["WATCH", "warn"],
    ["WARNING", "warn"],
    ["DISTRESS", "alarm"],
    ["CRITICAL", "alarm"],
    ["SEVERE", "alarm"],
    [undefined, "none"],
  ])("%s is %s", (result, state) => {
    expect(limitState(result)).toBe(state);
  });
});
