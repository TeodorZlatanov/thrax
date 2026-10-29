import { describe, expect, it } from "vitest";

import { limitState, parseBatchGet, parseParameterLimits } from "./yamcsApi";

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

/** Trimmed from the dev Yamcs's `GET /api/mdb/thrax/parameters/BALKAN2/BAT_SOC`. */
const STATE_OF_CHARGE = {
  name: "BAT_SOC",
  qualifiedName: "/BALKAN2/BAT_SOC",
  type: {
    engType: "float",
    unitSet: [{ unit: "%" }],
    defaultAlarm: {
      minViolations: 1,
      staticAlarmRange: [
        { level: "WARNING", minInclusive: 40.0 },
        { level: "CRITICAL", minInclusive: 20.0 },
      ],
      staticAlarmRanges: [
        { level: "WARNING", minInclusive: 40.0 },
        { level: "CRITICAL", minInclusive: 20.0 },
      ],
    },
  },
};

function withRanges(ranges: unknown) {
  return {
    ...STATE_OF_CHARGE,
    type: { ...STATE_OF_CHARGE.type, defaultAlarm: { staticAlarmRanges: ranges } },
  };
}

describe("the spacecraft database's limits", () => {
  it("reads State of charge's warning and alarm limits", () => {
    expect(parseParameterLimits(STATE_OF_CHARGE, "BAT_SOC")).toEqual([
      { level: "warn", value: 40 },
      { level: "alarm", value: 20 },
    ]);
  });

  it("gives a line for each bound, and names the levels as the limit chips do", () => {
    const ranges = [
      { level: "WATCH", minExclusive: 1, maxExclusive: 9 },
      { level: "SEVERE", maxInclusive: 12 },
    ];

    expect(parseParameterLimits(withRanges(ranges), "BAT_SOC")).toEqual([
      { level: "warn", value: 1 },
      { level: "warn", value: 9 },
      { level: "alarm", value: 12 },
    ]);
  });

  it("gives none for a parameter with no default alarm, such as Mode", () => {
    const mode = {
      name: "OBC_MODE",
      qualifiedName: "/BALKAN2/OBC_MODE",
      type: { engType: "enumeration" },
    };

    expect(parseParameterLimits(mode, "OBC_MODE")).toEqual([]);
  });

  it.each([
    ["not an object", null],
    ["another parameter's answer", STATE_OF_CHARGE, "BAT_V"],
    ["no type", { qualifiedName: "/BALKAN2/BAT_SOC" }],
    ["ranges that aren't a list", withRanges({ level: "WARNING", minInclusive: 40 })],
    ["a range at an unknown level", withRanges([{ level: "LOUD", minInclusive: 40 }])],
    ["a range with no level", withRanges([{ minInclusive: 40 }])],
    ["a bound that isn't a number", withRanges([{ level: "WARNING", minInclusive: "40" }])],
    ["a range with no bound", withRanges([{ level: "WARNING" }])],
  ])("refuses an answer with %s", (_, body, name = "BAT_SOC") => {
    expect(() => parseParameterLimits(body, name)).toThrow();
  });
});
