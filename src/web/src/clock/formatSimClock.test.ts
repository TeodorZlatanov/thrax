import { describe, expect, it } from "vitest";

import { browserClockReading, formatSimClock } from "./formatSimClock";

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
