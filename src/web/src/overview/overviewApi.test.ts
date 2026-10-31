import { describe, expect, it } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import {
  parseSafeModeStarts,
  SAFE_MODE_WINDOW_MS,
  safeModeEntries,
  safeSinceRangesUrl,
} from "./overviewApi";

// The real Yamcs's answer on the Live Mission, 2026-10-30, which has never been in safe mode:
// one range of SAFE_SINCE at GPS time 0.
const NEVER_SAFE = {
  range: [
    {
      count: 3887,
      engValues: [
        {
          type: "TIMESTAMP",
          stringValue: "1980-01-06T00:00:00.000Z",
          timestampValue: "315964819000",
        },
      ],
      counts: [3887],
      start: "2026-10-29T15:46:16.001Z",
      stop: "2026-10-30T11:23:30.176Z",
      otherCount: 0,
    },
  ],
};

function range(...stringValues: string[]) {
  return {
    count: stringValues.length,
    engValues: stringValues.map((stringValue) => ({ type: "TIMESTAMP", stringValue })),
    counts: stringValues.map(() => 1),
    start: "2026-10-29T00:00:00Z",
    stop: "2026-10-30T00:00:00Z",
    otherCount: 0,
  };
}

const NOW = Date.parse("2026-10-30T11:24:30Z");

describe("safe mode entries from SAFE_SINCE's ranges", () => {
  it("counts none when the spacecraft has never been in safe mode", () => {
    expect(parseSafeModeStarts(NEVER_SAFE)).toEqual([]);
    expect(parseSafeModeStarts({})).toEqual([]);
  });

  it("counts each SAFE_SINCE once, however many ranges it spans", () => {
    const body = {
      range: [
        range("1980-01-06T00:00:00.000Z"),
        range("2026-10-29T03:12:00.000Z"),
        range("1980-01-06T00:00:00.000Z"),
        // The same entry again, heard after a gap, then a second entry.
        range("2026-10-29T03:12:00.000Z", "2026-10-30T08:40:00.000Z"),
      ],
    };
    const starts = parseSafeModeStarts(body);
    expect(starts).toEqual([
      Date.parse("2026-10-29T03:12:00Z"),
      Date.parse("2026-10-30T08:40:00Z"),
    ]);
    expect(safeModeEntries(starts, NOW)).toBe(2);
  });

  it("leaves out an entry that began more than 30 days ago", () => {
    const old = NOW - SAFE_MODE_WINDOW_MS - 60_000;
    expect(safeModeEntries([old, NOW - 60_000], NOW)).toBe(1);
  });

  it("refuses an answer that isn't SAFE_SINCE's ranges", () => {
    expect(() => parseSafeModeStarts([])).toThrow("Not a ranges answer");
    expect(() => parseSafeModeStarts({ range: [{ count: 1 }] })).toThrow("A range has no values");
    expect(() =>
      parseSafeModeStarts({ range: [{ engValues: [{ type: "STRING", stringValue: "SAFE" }] }] }),
    ).toThrow("isn't a time");
  });

  it("asks for the 30 days to the Sim Clock's minute", () => {
    expect(safeSinceRangesUrl(LIVE_ADDRESSES, NOW)).toBe(
      "/yamcs/api/archive/thrax/parameters/BALKAN2/SAFE_SINCE/ranges" +
        "?start=2026-09-30T11%3A24%3A00.000Z&stop=2026-10-30T11%3A24%3A00.000Z",
    );
  });
});
