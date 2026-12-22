import { describe, expect, it } from "vitest";

import { formatLookAhead, lookAheadTo } from "./lookAhead";

describe("formatLookAhead", () => {
  it.each([
    [1, "+1 min"],
    [45, "+45 min"],
    [60, "+1 h"],
    [200, "+3 h 20 min"],
    [1440, "+24 h"],
  ])("reads %i minutes as %s", (minutes, text) => {
    expect(formatLookAhead(minutes)).toBe(text);
  });
});

describe("lookAheadTo", () => {
  const nowMs = Date.parse("2026-12-22T12:00:00Z");

  it.each([
    ["2026-12-22T12:00:01Z", 1],
    ["2026-12-22T15:20:00.400Z", 12_000],
    ["2026-12-23T12:00:00Z", 86_400],
  ])("reaches %s", (utc, seconds) => {
    expect(lookAheadTo(utc, nowMs)).toBe(seconds);
  });

  it.each(["2026-12-22T11:59:00Z", "2026-12-22T12:00:00Z", "2026-12-23T12:00:01Z"])(
    "can't show %s",
    (utc) => {
      expect(lookAheadTo(utc, nowMs)).toBeNull();
    },
  );
});
