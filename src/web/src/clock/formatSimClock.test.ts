import { describe, expect, it } from "vitest";

import {
  browserClockReading,
  type ClockReading,
  formatSimClock,
  heldText,
  parseClockReading,
  speedText,
} from "./formatSimClock";

describe("formatSimClock", () => {
  it("shows the day of year and the UTC time to the second", () => {
    const text = formatSimClock({
      utc: "2026-10-28T14:05:09.412+00:00",
      day_of_year: 301,
      mode: "live",
    });
    expect(text).toBe("DOY 301 · 14:05:09");
  });

  it("pads early days of the year to three digits", () => {
    const text = formatSimClock({
      utc: "2027-01-02T00:00:00.000+00:00",
      day_of_year: 2,
      mode: "live",
    });
    expect(text).toBe("DOY 002 · 00:00:00");
  });
});

describe("browserClockReading", () => {
  it("gives the browser's UTC with its day of year", () => {
    const text = formatSimClock(browserClockReading(new Date("2026-10-28T14:05:09.412Z")));
    expect(text).toBe("DOY 301 · 14:05:09");
  });

  it("counts 31 December of a leap year as day 366", () => {
    expect(browserClockReading(new Date("2028-12-31T23:59:59Z")).day_of_year).toBe(366);
  });
});

describe("a Scenario run's clock", () => {
  const reading = parseClockReading({
    utc: "2026-10-29T23:46:34.590+00:00",
    day_of_year: 302,
    mode: "scenario",
    speed: 60,
    speed_in_force: 1,
    paused: false,
    held: true,
  });

  it("marks its speed, or PAUSED", () => {
    expect(speedText(reading)).toBe("60×");
    expect(speedText({ ...reading, paused: true } as ClockReading)).toBe("PAUSED");
    expect(
      speedText(parseClockReading({ utc: "2026-10-31T10:00:00Z", day_of_year: 304, mode: "live" })),
    ).toBeNull();
  });

  it("says when a Pass holds it at 1x", () => {
    expect(heldText(reading)).toBe("1× during the Pass, 60× after LOS");
    expect(heldText({ ...reading, held: false } as ClockReading)).toBeNull();
  });

  it("refuses an idle Simulator's answer", () => {
    expect(() => parseClockReading({ mode: "idle" })).toThrow();
  });
});
