import { describe, expect, it } from "vitest";

import { LIVE_ADDRESSES, scenarioAddresses } from "../mission/missionAddresses";
import { type LogbookEntry, logbookDayUrl, parseLogbook } from "./logbookApi";
import { correctionStart, emptyDayText, entryRows, utcDay } from "./logbookView";

const NOTE: LogbookEntry = {
  id: 7,
  at: "2026-10-30T13:58:40Z",
  kind: "note",
  text: "Sent TX OFF",
  subject_kind: null,
  subject_id: null,
  corrects_entry_id: null,
  mission: "live",
};
const CORRECTION: LogbookEntry = {
  ...NOTE,
  id: 8,
  at: "2026-10-30T14:02:11Z",
  text: "Correction to the note of 13:58 UTC: it was TX ON",
  corrects_entry_id: 7,
  mission: "live",
};

describe("the Logbook answer", () => {
  it("is taken as it comes", () => {
    expect(parseLogbook([CORRECTION, NOTE])).toEqual([CORRECTION, NOTE]);
    expect(parseLogbook([])).toEqual([]);
  });

  it("is refused when an entry isn't one", () => {
    expect(() => parseLogbook({ entries: [] })).toThrow("Not a Logbook answer");
    expect(() => parseLogbook([{ ...NOTE, kind: "gossip" }])).toThrow();
    expect(() => parseLogbook([{ ...NOTE, at: "soon" }])).toThrow();
  });

  it("asks for a day and its kinds", () => {
    expect(logbookDayUrl(LIVE_ADDRESSES, "2026-10-30", [])).toBe(
      "/api/ops/logbook?day=2026-10-30&mission=live",
    );
    expect(logbookDayUrl(scenarioAddresses(7), "2026-10-30", ["note", "pass"])).toBe(
      "/api/ops/logbook?day=2026-10-30&kind=note&kind=pass&mission=7",
    );
  });
});

describe("the Logbook's rows", () => {
  it("give each entry's UTC time and text, and say which note a correction corrects", () => {
    expect(entryRows([CORRECTION, NOTE])).toEqual([
      {
        id: 8,
        mission: "live",
        time: "14:02:11",
        day: "2026-10-30",
        kind: "note",
        text: "Correction to the note of 13:58 UTC: it was TX ON",
        correction: "Corrects the note of 13:58 UTC",
        target: null,
        tone: null,
      },
      {
        id: 7,
        mission: "live",
        time: "13:58:40",
        day: "2026-10-30",
        kind: "note",
        text: "Sent TX OFF",
        correction: null,
        target: null,
        tone: null,
      },
    ]);
  });

  it("still mark a correction whose note is on another day", () => {
    expect(entryRows([CORRECTION])[0]?.correction).toBe("Corrects an earlier note");
  });

  it("lead a pass entry to its station's card on S4", () => {
    const los: LogbookEntry = {
      ...NOTE,
      kind: "pass",
      text: "LOS · DUBBO · 516 Frames, 3 lost, best 18.1 dB",
      subject_kind: "station",
      subject_id: "dubbo",
    };
    expect(entryRows([los])[0]?.target).toEqual({ screen: "ground-stations", stationId: "dubbo" });
  });

  it("lead a Command entry to S5", () => {
    const dump: LogbookEntry = {
      ...NOTE,
      kind: "command",
      text: "DUMP 2026-10-30T08:40:00Z 2026-10-30T09:12:00Z · COMPLETED",
      subject_kind: "command",
      subject_id: "1793351669570-172.26.0.8-0",
    };
    expect(entryRows([dump])[0]?.target).toEqual({ screen: "commanding" });
  });

  it("lead a mode entry to S3 plotting that mode", () => {
    const change: LogbookEntry = {
      ...NOTE,
      kind: "mode",
      text: "ADCS mode DETUMBLE → SUN",
      subject_kind: "parameter",
      subject_id: "ADCS_MODE",
    };
    expect(entryRows([change])[0]?.target).toEqual({ screen: "telemetry", plot: "ADCS_MODE" });
  });

  it("lead an alarm entry to S9, in its level's colour", () => {
    const raised: LogbookEntry = {
      ...NOTE,
      kind: "alarm",
      text: "ALARM raised · OBC_MODE SAFE",
      subject_kind: "alarm",
      subject_id: "/BALKAN2/OBC_MODE:2021-11-02T04:34:43.001000+00:00:8",
    };
    const acknowledged = { ...raised, text: "WARN acknowledged · BAT_SOC · Seen" };
    expect(entryRows([raised, acknowledged]).map((row) => [row.target, row.tone])).toEqual([
      [{ screen: "alarms" }, "alarm"],
      [{ screen: "alarms" }, "warning"],
    ]);
  });

  it("lead a Procedure entry to its run's record on S10", () => {
    const aborted: LogbookEntry = {
      ...NOTE,
      kind: "procedure",
      text: "Procedure ABORTED · Checklist v2 · at step 2: No Pass long enough",
      subject_kind: "run",
      subject_id: "12",
    };
    expect(entryRows([aborted])[0]?.target).toEqual({ screen: "procedures", runId: 12 });
    expect(entryRows([{ ...aborted, subject_id: "twelve" }])[0]?.target).toBeNull();
  });

  it("lead an Anomaly entry to it on S12", () => {
    const closed: LogbookEntry = {
      ...NOTE,
      kind: "anomaly",
      text: "AN-0007 CLOSED · Heater left OFF after a test",
      subject_kind: "anomaly",
      subject_id: "7",
    };
    expect(entryRows([closed])[0]?.target).toEqual({ screen: "anomalies", number: 7 });
  });

  it("lead a handover entry to that handover", () => {
    const signed: LogbookEntry = {
      ...NOTE,
      kind: "handover",
      text: "Handover signed · Quiet night",
      subject_kind: "handover",
      subject_id: "3",
    };
    expect(entryRows([signed])[0]?.target).toEqual({ screen: "handover", id: 3 });
  });

  it("start a correction with the note's time", () => {
    expect(correctionStart(NOTE)).toBe("Correction to the note of 13:58 UTC: ");
  });

  it("name an empty day, and take the day in UTC", () => {
    expect(emptyDayText("2026-10-30")).toBe("Nothing logged on 30 Oct.");
    expect(utcDay(Date.parse("2026-10-30T23:59:59Z"))).toBe("2026-10-30");
    expect(utcDay(Date.parse("2026-10-31T00:00:00Z"))).toBe("2026-10-31");
  });
});
