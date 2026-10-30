import { describe, expect, it } from "vitest";

import { type Alarm, alarmsUrl, parseAlarms } from "./alarmsApi";
import {
  alarmCount,
  alarmNotice,
  alarmRows,
  headerLine,
  limitText,
  raisedText,
} from "./alarmsView";
import { RECORDED_ALARMS, RECORDED_DUMP_ALARMS } from "./recordedAlarms";

const NOW = Date.parse("2021-11-02T09:00:00Z");

const SAFE: Alarm = {
  processor: "realtime",
  name: "/BALKAN2/OBC_MODE",
  seqNum: 10,
  level: "ALARM",
  triggeredAt: "2021-11-02T04:17:37.001Z",
  receivedAt: "2026-10-30T13:37:16.428Z",
  value: "SAFE",
  limit: null,
  outOfLimits: true,
  acknowledged: false,
};

const LOW_CHARGE: Alarm = {
  processor: "realtime",
  name: "/BALKAN2/BAT_SOC",
  seqNum: 9,
  level: "ALARM",
  triggeredAt: "2021-11-02T04:17:27.001Z",
  receivedAt: "2026-10-30T13:37:16.405Z",
  value: 10,
  limit: { side: "below", bound: 20 },
  outOfLimits: false,
  acknowledged: false,
};

const WARM_BATTERY: Alarm = {
  ...LOW_CHARGE,
  name: "/BALKAN2/BAT_T",
  seqNum: 3,
  level: "WARN",
  triggeredAt: "2021-11-02T08:00:00.001Z",
  value: 47.25,
  limit: { side: "above", bound: 45 },
  outOfLimits: true,
};

describe("Yamcs's active alarms", () => {
  it("are read from the recorded answer: an enumeration alarm and a limit alarm", () => {
    expect(parseAlarms(RECORDED_ALARMS, "realtime")).toEqual([SAFE, LOW_CHARGE]);
  });

  it("are read from the dump processor, at the time the sample was recorded", () => {
    const [dumped] = parseAlarms(RECORDED_DUMP_ALARMS, "dump");
    expect(dumped).toMatchObject({
      processor: "dump",
      name: "/BALKAN2/BAT_SOC",
      level: "WARN",
      triggeredAt: "2021-11-02T01:30:27.001Z",
      value: 30,
      limit: { side: "below", bound: 40 },
    });
    expect(alarmsUrl("dump")).toBe("/yamcs/api/processors/thrax/dump/alarms");
  });

  it("are none when Yamcs leaves the list out", () => {
    expect(parseAlarms({}, "realtime")).toEqual([]);
  });

  it("are refused when the answer isn't Yamcs's", () => {
    expect(() => parseAlarms([], "realtime")).toThrow("Not an alarms answer");
    expect(() => parseAlarms({ alarms: [{ type: "PARAMETER" }] }, "realtime")).toThrow(
      "Not a Yamcs parameter alarm",
    );
    const watch = structuredClone(RECORDED_ALARMS.alarms[0]) as Record<string, unknown>;
    watch.severity = "WATCH";
    expect(() => parseAlarms({ alarms: [watch] }, "realtime")).toThrow("doesn't use: WATCH");
  });

  it("are read from the live processor", () => {
    expect(alarmsUrl("realtime")).toBe("/yamcs/api/processors/thrax/realtime/alarms");
  });
});

describe("the open alarms card", () => {
  it("lists the worst first, then the newest", () => {
    const rows = alarmRows([WARM_BATTERY, LOW_CHARGE, SAFE], NOW);
    expect(rows.map((row) => row.parameter)).toEqual(["OBC_MODE", "BAT_SOC", "BAT_T"]);
  });

  it("gives each row its value, limit, time and state", () => {
    expect(alarmRows([LOW_CHARGE, SAFE], NOW)).toEqual([
      {
        key: "realtime:/BALKAN2/OBC_MODE:10",
        level: "ALARM",
        parameter: "OBC_MODE",
        value: "SAFE",
        limit: null,
        raised: "04:17:37",
        dumped: false,
        state: "UNACKNOWLEDGED",
        outOfLimits: true,
      },
      {
        key: "realtime:/BALKAN2/BAT_SOC:9",
        level: "ALARM",
        parameter: "BAT_SOC",
        value: "10.0 %",
        limit: "below 20 %",
        raised: "04:17:27",
        dumped: false,
        state: "UNACKNOWLEDGED",
        outOfLimits: false,
      },
    ]);
    expect(alarmRows([{ ...LOW_CHARGE, acknowledged: true }], NOW)[0]?.state).toBe("ACKNOWLEDGED");
  });

  it("says which alarms came down in a Dump", () => {
    const rows = alarmRows([{ ...WARM_BATTERY, processor: "dump" }, SAFE], NOW);
    expect(rows.map((row) => row.dumped)).toEqual([false, true]);
  });

  it("puts the limit crossed in words, with the parameter's unit", () => {
    expect(limitText({ side: "above", bound: 45 }, "BAT_T")).toBe("above 45 °C");
    expect(limitText({ side: "above", bound: 5 }, "POINT_ERR")).toBe("above 5°");
    expect(limitText({ side: "below", bound: -20 }, "BAT_T")).toBe("below -20 °C");
  });

  it("says the day of an alarm raised before today", () => {
    expect(raisedText("2021-11-02T04:17:27.001Z", NOW)).toBe("04:17:27");
    expect(raisedText("2021-11-01T23:59:59.001Z", NOW)).toBe("2021-11-01 23:59:59");
  });
});

describe("the alarm count", () => {
  it("is hidden when nothing waits to be acknowledged", () => {
    expect(alarmCount([])).toBeNull();
    expect(alarmCount([{ ...SAFE, acknowledged: true }])).toBeNull();
  });

  it("is red when any waiting alarm is ALARM, amber when all are WARN", () => {
    expect(alarmCount([WARM_BATTERY, SAFE])).toEqual({ count: 2, tone: "alarm" });
    expect(alarmCount([WARM_BATTERY, { ...SAFE, acknowledged: true }])).toEqual({
      count: 1,
      tone: "warning",
    });
  });

  it("is in S9's header line", () => {
    expect(headerLine([WARM_BATTERY, SAFE])).toBe("2 unacknowledged");
    expect(headerLine([])).toBe("Nothing waits to be acknowledged");
  });
});

describe("the alarm notice", () => {
  it("shows the newest alarm to arrive that waits, and how many others wait", () => {
    const later = { ...WARM_BATTERY, receivedAt: "2026-10-30T13:40:00Z" };
    expect(alarmNotice([SAFE, later, LOW_CHARGE])).toEqual({
      alarm: later,
      parameter: "BAT_T",
      reading: "47.3 °C · above 45 °C",
      dumped: null,
      more: 2,
    });
  });

  it("says when a dumped sample happened", () => {
    const dumped: Alarm = { ...LOW_CHARGE, processor: "dump", receivedAt: "2026-10-30T13:40:00Z" };
    expect(alarmNotice([SAFE, dumped])?.dumped).toBe("Seen in a Dump, at 04:17 UTC");
  });

  it("moves on once an alarm is acknowledged, and goes when none waits", () => {
    expect(alarmNotice([{ ...SAFE, acknowledged: true }, LOW_CHARGE])?.alarm).toBe(LOW_CHARGE);
    expect(alarmNotice([{ ...SAFE, acknowledged: true }])).toBeNull();
  });
});
