import { describe, expect, it } from "vitest";

import {
  formatOffset,
  onboardFromUtc,
  onboardLine,
  parseOnboardOffset,
  utcFromOnboard,
} from "./onboardTime";

function packet(generationTime: string, receptionTime: string) {
  return { id: { name: "/BALKAN2/housekeeping" }, generationTime, receptionTime };
}

describe("the onboard time offset", () => {
  it("is the packet's onboard time minus when Yamcs received it", () => {
    const offset = parseOnboardOffset({
      packet: [packet("2026-10-30T12:00:01.003Z", "2026-10-30T12:00:00.005Z")],
    });

    expect(offset).toEqual({
      offsetS: 0.998,
      measuredAtMs: Date.parse("2026-10-30T12:00:00.005Z"),
    });
  });

  it("is measured from the live copy when a dumped copy of the same minute came down later", () => {
    const offset = parseOnboardOffset({
      packet: [
        packet("2026-10-30T12:00:00.400Z", "2026-10-30T14:31:12.000Z"),
        packet("2026-10-30T12:00:00.400Z", "2026-10-30T12:00:00.002Z"),
        packet("2026-10-30T11:59:59.400Z", "2026-10-30T11:59:59.002Z"),
      ],
    });

    expect(offset?.offsetS).toBeCloseTo(0.398);
  });

  it("is unknown before any Housekeeping, and refuses an answer that isn't one", () => {
    expect(parseOnboardOffset({})).toBeNull();
    expect(() => parseOnboardOffset({ packet: [{ generationTime: "soon" }] })).toThrow();
    expect(() => parseOnboardOffset("no")).toThrow();
  });

  it("shows signed, to 0.1 s", () => {
    expect(formatOffset(0.998)).toBe("+1.0 s");
    expect(formatOffset(0.4)).toBe("+0.4 s");
    expect(formatOffset(-0.002)).toBe("+0.0 s");
    expect(formatOffset(-1.26)).toBe("−1.3 s");
  });
});

describe("converting between UTC and onboard time", () => {
  const AT = Date.parse("2026-10-30T18:00:00Z");
  const OFFSET = { offsetS: 1.3, measuredAtMs: AT };

  it("adds the offset going onboard and takes it off coming back", () => {
    expect(onboardFromUtc(AT, OFFSET)).toBe(AT + 1300);
    expect(utcFromOnboard(AT + 1300, OFFSET)).toBe(AT);
  });

  it("takes a zero offset before one is measured", () => {
    expect(onboardFromUtc(AT, null)).toBe(AT);
    expect(utcFromOnboard(AT, null)).toBe(AT);
  });

  it("says what a time to run is stored as, and with which offset", () => {
    expect(onboardLine(AT, OFFSET)).toBe("Onboard 18:00:01.3 · offset +1.3 s");
    expect(onboardLine(AT, null)).toBe(
      "Onboard 18:00:00.0 · offset not measured yet, taken as 0.0 s",
    );
  });
});
