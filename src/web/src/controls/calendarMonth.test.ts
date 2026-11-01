import { describe, expect, it } from "vitest";

import { addDays, addMonths, calendarDays, dayText, monthHeading, monthOf } from "./calendarMonth";

describe("the calendar month", () => {
  it("shows whole weeks from Monday, filled from the months either side", () => {
    // November 2026 starts on a Sunday and ends on a Monday.
    const days = calendarDays({ year: 2026, month: 10 });

    expect(days[0]).toBe("2026-10-26");
    expect(days[6]).toBe("2026-11-01");
    expect(days.at(-1)).toBe("2026-12-06");
    expect(days).toHaveLength(42);
  });

  it("adds no days when the month starts on a Monday and ends on a Sunday", () => {
    // February 2027 runs from a Monday to a Sunday.
    const days = calendarDays({ year: 2027, month: 1 });

    expect([days[0], days.at(-1), days.length]).toEqual(["2027-02-01", "2027-02-28", 28]);
  });

  it("moves across a year's end", () => {
    expect(addMonths({ year: 2026, month: 11 }, 1)).toEqual({ year: 2027, month: 0 });
    expect(addMonths({ year: 2026, month: 0 }, -1)).toEqual({ year: 2025, month: 11 });
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  });

  it("names the month and the day", () => {
    expect(monthHeading(monthOf("2026-11-01"))).toBe("November 2026");
    expect(dayText("2026-11-01")).toBe("1 Nov 2026");
  });
});
