import { describe, expect, it } from "vitest";

import { rangeLabel } from "./plotRange";

describe("a plotted range in words", () => {
  it("names the day once when the range stays inside it", () => {
    expect(
      rangeLabel({
        startMs: Date.parse("2026-10-30T03:10:00Z"),
        endMs: Date.parse("2026-10-30T04:10:00Z"),
      }),
    ).toBe("30 Oct 03:10 to 04:10 UTC");
  });

  it("names both days when it crosses midnight UTC", () => {
    expect(
      rangeLabel({
        startMs: Date.parse("2026-10-30T23:40:00Z"),
        endMs: Date.parse("2026-10-31T00:40:00Z"),
      }),
    ).toBe("30 Oct 23:40 to 31 Oct 00:40 UTC");
  });
});
