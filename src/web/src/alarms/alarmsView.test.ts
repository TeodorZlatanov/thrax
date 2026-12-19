import { describe, expect, it } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import type { PassesAnswer } from "../passes/passesApi";
import { type Alarm, alarmsUrl, parseAlarms, parsePastAlarms, pastAlarmsUrl } from "./alarmsApi";
import {
  alarmCount,
  alarmNotice,
  alarmRows,
  headerLine,
  limitText,
  pastAlarmRows,
  raisedText,
  shelveChoices,
} from "./alarmsView";
import type { MissionAlarm } from "./useAlarms";
import {
  RECORDED_ALARMS,
  RECORDED_DUMP_ALARMS,
  RECORDED_EVENT_ALARMS,
  RECORDED_PAST_ALARMS,
  RECORDED_SHELVED_ALARMS,
} from "./recordedAlarms";

const NOW = Date.parse("2021-11-02T09:00:00Z");

/** The alarms as BALKAN-2-SIM's, which the screens hold them as. */
const live = (alarms: readonly Alarm[]): MissionAlarm[] =>
  alarms.map((alarm) => ({ ...alarm, mission: "live" }));

const SAFE: MissionAlarm = {
  mission: "live",
  processor: "realtime",
  kind: "parameter",
  name: "/BALKAN2/OBC_MODE",
  seqNum: 10,
  level: "ALARM",
  triggeredAt: "2021-11-02T04:17:37.001Z",
  receivedAt: "2026-10-30T13:37:16.428Z",
  value: "SAFE",
  limit: null,
  outOfLimits: true,
  acknowledged: false,
  shelvedUntil: null,
};

const LOW_CHARGE: MissionAlarm = {
  mission: "live",
  processor: "realtime",
  kind: "parameter",
  name: "/BALKAN2/BAT_SOC",
  seqNum: 9,
  level: "ALARM",
  triggeredAt: "2021-11-02T04:17:27.001Z",
  receivedAt: "2026-10-30T13:37:16.405Z",
  value: 10,
  limit: { side: "below", bound: 20 },
  outOfLimits: false,
  acknowledged: false,
  shelvedUntil: null,
};

const WARM_BATTERY: MissionAlarm = {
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
    expect(live(parseAlarms(RECORDED_ALARMS, "realtime"))).toEqual([SAFE, LOW_CHARGE]);
  });

  it("are read from the dump processor, at the time the sample was recorded", () => {
    const [dumped] = live(parseAlarms(RECORDED_DUMP_ALARMS, "dump"));
    expect(dumped).toMatchObject({
      processor: "dump",
      name: "/BALKAN2/BAT_SOC",
      level: "WARN",
      triggeredAt: "2021-11-02T01:30:27.001Z",
      value: 30,
      limit: { side: "below", bound: 40 },
    });
    expect(alarmsUrl(LIVE_ADDRESSES, "dump")).toBe("/yamcs/api/processors/thrax/dump/alarms");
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
    expect(alarmsUrl(LIVE_ADDRESSES, "realtime")).toBe(
      "/yamcs/api/processors/thrax/realtime/alarms",
    );
  });
});

describe("the open alarms card", () => {
  it("lists the worst first, then the newest", () => {
    const rows = alarmRows([WARM_BATTERY, LOW_CHARGE, SAFE], NOW);
    expect(rows.map((row) => row.subject)).toEqual(["OBC_MODE", "BAT_SOC", "BAT_T"]);
  });

  it("gives each row its value, limit, time and state", () => {
    expect(alarmRows([LOW_CHARGE, SAFE], NOW)).toEqual([
      {
        key: "live:realtime:/BALKAN2/OBC_MODE:10",
        mission: "live",
        level: "ALARM",
        subject: "OBC_MODE",
        plot: "OBC_MODE",
        value: "SAFE",
        limit: null,
        raised: "04:17:37",
        dumped: false,
        state: "UNACKNOWLEDGED",
        shelvedUntil: null,
        outOfLimits: true,
        now: "Out of limits",
      },
      {
        key: "live:realtime:/BALKAN2/BAT_SOC:9",
        mission: "live",
        level: "ALARM",
        subject: "BAT_SOC",
        plot: "BAT_SOC",
        value: "10.0 %",
        limit: "below 20 %",
        raised: "04:17:27",
        dumped: false,
        state: "UNACKNOWLEDGED",
        shelvedUntil: null,
        outOfLimits: false,
        now: "Back in limits",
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
      subject: "BAT_T",
      reading: "47.3 °C · above 45 °C",
      dumped: null,
      more: 2,
    });
  });

  it("says when a dumped sample happened", () => {
    const dumped: MissionAlarm = {
      ...LOW_CHARGE,
      processor: "dump",
      receivedAt: "2026-10-30T13:40:00Z",
    };
    expect(alarmNotice([SAFE, dumped])?.dumped).toBe("Seen in a Dump, at 04:17 UTC");
  });

  it("moves on once an alarm is acknowledged, and goes when none waits", () => {
    expect(alarmNotice([{ ...SAFE, acknowledged: true }, LOW_CHARGE])?.alarm).toBe(LOW_CHARGE);
    expect(alarmNotice([{ ...SAFE, acknowledged: true }])).toBeNull();
  });
});

const SHELVED: MissionAlarm = { ...WARM_BATTERY, shelvedUntil: "2021-11-02T10:04:45.742Z" };

describe("a shelved alarm", () => {
  it("is read with when its shelve ends", () => {
    const [pointing] = live(parseAlarms(RECORDED_SHELVED_ALARMS, "realtime"));
    expect(pointing?.shelvedUntil).toBe("2026-10-30T15:04:45.742Z");
  });

  it("shows SHELVED until its end, raises no notice, and isn't counted", () => {
    const [row] = alarmRows([SHELVED], NOW);
    expect(row?.state).toBe("SHELVED");
    expect(row?.shelvedUntil).toBe("until 10:04 UTC");
    expect(alarmNotice([SHELVED])).toBeNull();
    expect(alarmCount([SHELVED])).toBeNull();
    expect(headerLine([SHELVED, SAFE])).toBe("1 unacknowledged · 1 shelved");
  });

  it("can be shelved for an hour, four hours, or until the next usable Pass", () => {
    const pass = {
      id: "plana-1",
      station_id: "plana",
      aos: "2021-11-02T10:30:00Z",
      los: "2021-11-02T10:40:00Z",
      duration_s: 600,
      max_elevation_deg: 40,
      maintenance: null,
    };
    const answer = { kind: "passes", passes: [pass] } as unknown as PassesAnswer;
    expect(shelveChoices(answer, NOW)).toEqual([
      { label: "1 hour", durationMs: 3_600_000 },
      { label: "4 hours", durationMs: 14_400_000 },
      { label: "Until the next AOS", durationMs: 5_400_000 },
    ]);
    expect(shelveChoices(null, NOW)[2]).toEqual({ label: "Until the next AOS", durationMs: null });
  });
});

describe("the history card", () => {
  // The test samples were timed in 2021 and received in 2026, so both read as dumped.
  it("keeps the archived alarms that are over, with their acknowledgement and clear", () => {
    const past = parsePastAlarms(RECORDED_PAST_ALARMS);
    expect(pastAlarmRows(past, Date.parse("2026-10-30T14:00:00Z"))).toEqual([
      {
        key: "/BALKAN2/BAT_SOC:2021-11-02T04:29:27.001Z",
        level: "WARN",
        subject: "BAT_SOC",
        value: "30.0 %",
        raised: "2021-11-02 04:29:27",
        dumped: true,
        acknowledged: "13:49:27",
        cleared: "13:49:27",
        comment: null,
      },
      {
        key: "/BALKAN2/BAT_SOC:2021-11-02T01:30:27.001Z",
        level: "WARN",
        subject: "BAT_SOC",
        value: "30.0 %",
        raised: "2021-11-02 01:30:27",
        dumped: true,
        acknowledged: "13:54:24",
        cleared: "13:54:24",
        comment: null,
      },
    ]);
  });

  it("leaves out an acknowledged alarm still out of limits, which Yamcs clears in year 1", () => {
    const [cleared] = RECORDED_PAST_ALARMS.alarms;
    const waiting = {
      ...cleared,
      clearInfo: { ...cleared.clearInfo, clearTime: "0001-01-01T00:00:00Z" },
    };
    expect(parsePastAlarms({ alarms: [waiting] })).toEqual([]);
  });

  it("reads the last 7 days, newest first", () => {
    expect(pastAlarmsUrl(LIVE_ADDRESSES, Date.parse("2026-10-30T14:20:42Z"))).toBe(
      "/yamcs/api/archive/thrax/alarms?start=2026-10-23T14%3A00%3A00.000Z&order=desc&limit=200",
    );
  });
});

describe("an alarm from an ops event", () => {
  const [stale] = live(parseAlarms(RECORDED_EVENT_ALARMS, "realtime"));

  it("is read with its message", () => {
    expect(stale).toMatchObject({
      kind: "event",
      name: "/yamcs/event/ops/element-set-stale",
      level: "WARN",
      value: "Element set stale: 3.4 days old",
      limit: null,
      outOfLimits: true,
    });
  });

  it("is listed by its message, with nothing to plot", () => {
    const [row] = alarmRows(stale ? [stale] : [], NOW);
    expect(row).toMatchObject({
      subject: "Element set stale: 3.4 days old",
      plot: null,
      value: "",
    });
  });

  it("is noticed by its message alone", () => {
    expect(alarmNotice(stale ? [stale] : [])).toMatchObject({
      subject: "Element set stale: 3.4 days old",
      reading: "",
    });
  });
});
