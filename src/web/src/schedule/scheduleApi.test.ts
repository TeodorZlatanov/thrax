import { describe, expect, it } from "vitest";

import { parseScheduleReport } from "./scheduleApi";

// A list report as Yamcs 5.13.7 archived it: PING at 18:00:00 (sequence count 12) and TX OFF at
// 18:10:00.5 (14), sent from a test with its time in 2020.
const LIST_REPORT = {
  packet: "CGTABwAnIAsNAAcAAEzHySEAAAJq44mgAAAAAABkAAxq44v4gAAAAABkAA5RAg==",
  id: { name: "/BALKAN2/schedule_report" },
  generationTime: "2020-10-31T06:39:11.001Z",
};

describe("BALKAN-2-SIM's list report", () => {
  it("reads each entry's run time and the Command it names", () => {
    expect(parseScheduleReport({ packet: [LIST_REPORT] })).toEqual({
      generationMs: Date.parse("2020-10-31T06:39:11.001Z"),
      entries: [
        { runAtMs: Date.parse("2026-10-29T18:00:00Z"), apid: 100, sequenceCount: 12 },
        { runAtMs: Date.parse("2026-10-29T18:10:00.500Z"), apid: 100, sequenceCount: 14 },
      ],
    });
  });

  it("is null before any list has come down", () => {
    expect(parseScheduleReport({})).toBeNull();
  });

  it("refuses an answer that isn't one", () => {
    expect(() => parseScheduleReport({ packet: "x" })).toThrow();
    expect(() => parseScheduleReport({ packet: [{ ...LIST_REPORT, packet: "CGQ=" }] })).toThrow();
  });
});
