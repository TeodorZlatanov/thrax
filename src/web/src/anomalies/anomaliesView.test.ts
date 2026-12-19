import { describe, expect, it } from "vitest";

import { parseAnomalies, parseAnomaly } from "./anomaliesApi";
import {
  alarmChoices,
  anomalyFromAlarm,
  anomalyFromEntry,
  anomalyName,
  anomalyRows,
  entryChoices,
  headerLine,
  historyLines,
  linkOpens,
  runChoices,
  stateActions,
  timeText,
  viewProblems,
  viewRange,
  viewText,
} from "./anomaliesView";
import { RECORDED_ANOMALIES } from "./recordedAnomalies";

const list = parseAnomalies(RECORDED_ANOMALIES.anomalies);
const investigating = parseAnomaly(RECORDED_ANOMALIES.investigating);
const closed = parseAnomaly(RECORDED_ANOMALIES.closed);
const SAME_DAY = Date.parse("2026-10-31T12:00:00Z");

describe("parsing the ops service's Anomalies", () => {
  it("reads the list and one Anomaly with its evidence", () => {
    expect(list.map((each) => each.state)).toEqual(["INVESTIGATING", "OPEN", "CLOSED"]);
    expect(investigating.views.map((view) => view.parameter)).toEqual(["BAT_T"]);
    expect(investigating.links.map((link) => link.kind)).toEqual(["alarm", "entry", "run"]);
    expect(closed.resolution).toBe("Timed out between passes");
  });

  it("refuses answers of the wrong shape", () => {
    expect(() =>
      parseAnomalies([{ ...RECORDED_ANOMALIES.anomalies[0], state: "PARKED" }]),
    ).toThrow();
    expect(() =>
      parseAnomaly({ ...RECORDED_ANOMALIES.investigating, views: [{ id: 1 }] }),
    ).toThrow();
    expect(() =>
      parseAnomaly({ ...RECORDED_ANOMALIES.investigating, links: [{ kind: "note" }] }),
    ).toThrow();
  });
});

describe("S12's list", () => {
  it("names each Anomaly by its number", () => {
    expect(anomalyName(7)).toBe("AN-0007");
    expect(anomalyName(12345)).toBe("AN-12345");
  });

  it("counts them by state in the header", () => {
    expect(headerLine(list)).toBe("1 open · 1 investigating · 1 closed");
    expect(headerLine([])).toBe("No Anomalies");
  });

  it("gives each row its name, state chip in its colour, and times", () => {
    expect(anomalyRows(list, SAME_DAY)).toEqual([
      {
        number: 1,
        mission: "live",
        name: "AN-0001",
        title: "Battery cold after HEATER OFF",
        state: "INVESTIGATING",
        tone: "info",
        opened: "09:00:00",
        changed: "09:15:00",
      },
      {
        number: 2,
        mission: "live",
        name: "AN-0002",
        title: "Frames lost at Plana",
        state: "OPEN",
        tone: "warning",
        opened: "09:05:00",
        changed: "09:05:00",
      },
      {
        number: 3,
        mission: "live",
        name: "AN-0003",
        title: "Command failed: TX_OFF",
        state: "CLOSED",
        tone: "",
        opened: "09:10:00",
        changed: "09:25:00",
      },
    ]);
    expect(anomalyRows(list, Date.parse("2026-11-01T08:00:00Z"))[0].opened).toBe(
      "2026-10-31 09:00:00",
    );
  });
});

describe("an Anomaly's card", () => {
  it("offers the changes its state allows", () => {
    expect(stateActions("OPEN")).toEqual(["investigate", "close"]);
    expect(stateActions("INVESTIGATING")).toEqual(["close"]);
    expect(stateActions("CLOSED")).toEqual(["reopen"]);
  });

  it("lists its history, oldest first, with a closing's resolution", () => {
    expect(historyLines(investigating, SAME_DAY)).toEqual([
      "09:00:00 · opened",
      "09:15:00 · INVESTIGATING",
    ]);
    expect(historyLines(closed, SAME_DAY)).toEqual([
      "09:10:00 · opened",
      "09:25:00 · CLOSED · Timed out between passes",
    ]);
  });
});

describe("an Anomaly's evidence", () => {
  it("puts a saved view in words and opens S3 on its range", () => {
    const [view] = investigating.views;

    expect(viewText(view)).toBe("BAT_T · 31 Oct 03:10 to 04:10 UTC");
    expect(viewRange(view)).toEqual({
      startMs: Date.parse("2026-10-31T03:10:00Z"),
      endMs: Date.parse("2026-10-31T04:10:00Z"),
    });
  });

  it("checks the view form: real UTC times, the end after the start", () => {
    expect(viewProblems("2026-10-31 03:10:00", "2026-10-31 04:10:00")).toEqual({});
    expect(viewProblems("2026-10-31 04:10:00", "2026-10-31 03:10:00")).toEqual({
      end: "End must be after the start",
    });
    expect(viewProblems("yesterday", "2026-10-31 04:10:00")).toEqual({
      start: "Enter a UTC time, such as 2026-10-31 03:10:00",
    });
    expect(timeText(Date.parse("2026-10-31T03:10:00Z"))).toBe("2026-10-31 03:10:00");
  });

  it("opens each link's own screen", () => {
    expect(investigating.links.map(linkOpens)).toEqual([
      { screen: "alarms" },
      { screen: "logbook", day: "2026-10-31" },
      { screen: "procedures", runId: 4 },
    ]);
    expect(linkOpens({ kind: "entry", target: "812" })).toBeNull();
  });

  it("offers alarms once each, newest first, open and over alike", () => {
    const alarm = {
      kind: "event" as const,
      name: "/yamcs/event/ops/command-failed-41",
      level: "WARN" as const,
      value: "Command failed: TX_OFF · TIMED OUT",
      triggeredAt: "2026-10-30T14:15:49.000Z",
    };
    const newer = {
      ...alarm,
      kind: "parameter" as const,
      name: "/BALKAN2/BAT_SOC",
      level: "ALARM" as const,
      value: 18.2,
      triggeredAt: "2026-10-31T08:00:00.000Z",
    };

    expect(alarmChoices([alarm, newer, alarm], SAME_DAY)).toEqual([
      {
        kind: "alarm",
        target: "/BALKAN2/BAT_SOC@2026-10-31T08:00:00.000Z",
        label: "ALARM · BAT_SOC 18.2 · 08:00:00",
        atMs: Date.parse("2026-10-31T08:00:00Z"),
      },
      {
        kind: "alarm",
        target: "/yamcs/event/ops/command-failed-41@2026-10-30T14:15:49.000Z",
        label: "WARN · Command failed: TX_OFF · TIMED OUT · 2026-10-30 14:15:49",
        atMs: Date.parse("2026-10-30T14:15:49Z"),
      },
    ]);
  });

  it("offers entries by their day and id, and runs by their id", () => {
    const entry = {
      id: 812,
      at: "2026-10-31T03:12:40Z",
      kind: "command" as const,
      text: "HEATER OFF · COMPLETED",
      subject_kind: "command",
      subject_id: "1",
      corrects_entry_id: null,
      mission: "live",
    };
    const run = {
      id: 4,
      procedure_id: "safe-mode-recovery",
      version: 1,
      title: "Safe mode recovery",
      started_at: "2026-10-31T09:12:40Z",
      ended_at: null,
      outcome: "ACTIVE" as const,
      reason: null,
    };

    expect(entryChoices([entry], SAME_DAY)).toEqual([
      {
        kind: "entry",
        target: "2026-10-31/812",
        label: "HEATER OFF · COMPLETED · 03:12:40",
        atMs: Date.parse(entry.at),
      },
    ]);
    expect(runChoices([run], SAME_DAY)[0]).toMatchObject({
      target: "4",
      label: "Safe mode recovery v1 · ACTIVE · 09:12:40",
    });
  });
});

describe("Open Anomaly", () => {
  const lowCharge = {
    kind: "parameter" as const,
    name: "/BALKAN2/BAT_SOC",
    level: "ALARM" as const,
    value: 18.2,
    triggeredAt: "2026-10-31T08:00:00.000Z",
    limit: { side: "below" as const, bound: 20 },
  };

  it("titles a parameter alarm by its limit, links it, and saves the hour around it", () => {
    expect(anomalyFromAlarm(lowCharge, SAME_DAY)).toEqual({
      title: "BAT_SOC below 20 %",
      links: [
        {
          kind: "alarm",
          target: "/BALKAN2/BAT_SOC@2026-10-31T08:00:00.000Z",
          label: "ALARM · BAT_SOC 18.2 · 08:00:00",
        },
      ],
      views: [
        {
          parameter: "BAT_SOC",
          start: "2026-10-31T07:30:00.000Z",
          end: "2026-10-31T08:30:00.000Z",
        },
      ],
    });
  });

  it("titles an alarm with no limit, such as safe mode, by its value", () => {
    const safe = { ...lowCharge, name: "/BALKAN2/OBC_MODE", value: "SAFE", limit: null };

    expect(anomalyFromAlarm(safe, SAME_DAY).title).toBe("OBC_MODE SAFE");
  });

  it("titles an event alarm by its message, and saves no view", () => {
    const failed = {
      kind: "event" as const,
      name: "/yamcs/event/ops/command-failed-41",
      level: "WARN" as const,
      value: "Command failed: TX_OFF · TIMED OUT",
      triggeredAt: "2026-10-30T14:15:49.000Z",
    };

    const start = anomalyFromAlarm(failed, SAME_DAY);

    expect(start.title).toBe("Command failed: TX_OFF · TIMED OUT");
    expect(start.views).toEqual([]);
    expect(start.links).toHaveLength(1);
  });

  it("titles an Anomaly from an entry with its line, and links the entry", () => {
    const entry = {
      id: 812,
      at: "2026-10-31T03:12:40Z",
      kind: "command" as const,
      text: "HEATER OFF · COMPLETED",
      subject_kind: "command",
      subject_id: "1",
      corrects_entry_id: null,
      mission: "live",
    };

    expect(anomalyFromEntry(entry, SAME_DAY)).toEqual({
      title: "HEATER OFF · COMPLETED",
      links: [
        { kind: "entry", target: "2026-10-31/812", label: "HEATER OFF · COMPLETED · 03:12:40" },
      ],
      views: [],
    });
  });
});
