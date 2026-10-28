import { describe, expect, it } from "vitest";

import type { EclipseList } from "./eclipsesApi";
import { formatCountdownInWords, illuminationAt, illuminationBadge } from "./illumination";

const NOW = Date.parse("2026-10-28T14:00:00Z");
const first = { entry: "2026-10-28T14:12:50Z", exit: "2026-10-28T14:48:14Z", duration_s: 2124 };
const second = { entry: "2026-10-28T15:47:31Z", exit: "2026-10-28T16:22:55Z", duration_s: 2124 };

function list(...eclipses: (typeof first)[]): EclipseList {
  return {
    kind: "eclipses",
    sim_clock_utc: "2026-10-28T14:00:00Z",
    element_set_epoch: "2026-10-28T06:12:00Z",
    eclipses,
  };
}

describe("the illumination at a moment", () => {
  it("is sunlit before an eclipse, with its entry next", () => {
    expect(illuminationAt([first, second], NOW)).toEqual({
      sunlit: true,
      nextChange: first.entry,
    });
  });

  it("switches to eclipse exactly at entry, and back exactly at exit", () => {
    const entry = Date.parse(first.entry);
    const exit = Date.parse(first.exit);

    expect(illuminationAt([first, second], entry - 1).sunlit).toBe(true);
    expect(illuminationAt([first, second], entry)).toEqual({
      sunlit: false,
      nextChange: first.exit,
    });
    expect(illuminationAt([first, second], exit)).toEqual({
      sunlit: true,
      nextChange: second.entry,
    });
  });

  it("is sunlit with nothing next when no eclipse is left", () => {
    expect(illuminationAt([first], Date.parse(first.exit) + 1000)).toEqual({
      sunlit: true,
      nextChange: null,
    });
  });
});

describe("countdowns in words", () => {
  it("pads the seconds, drops the minutes under one, and adds hours over one", () => {
    expect(formatCountdownInWords(482_000)).toBe("8 min 02 s");
    expect(formatCountdownInWords(45_000)).toBe("45 s");
    expect(formatCountdownInWords(3_730_000)).toBe("1 h 02 min 10 s");
  });

  it("rounds up to the whole second, as the pass countdowns do", () => {
    expect(formatCountdownInWords(44_100)).toBe("45 s");
  });
});

describe("the illumination badge", () => {
  it("counts down to the next entry while sunlit", () => {
    expect(illuminationBadge(list(first, second), false, NOW)).toEqual({
      kind: "state",
      sunlit: true,
      lead: "Sunlit · eclipse in 12 min 50 s",
      detail: "Entry 14:12:50 UTC",
      stale: false,
    });
  });

  it("counts down to the exit in eclipse", () => {
    const badge = illuminationBadge(list(first, second), false, Date.parse("2026-10-28T14:40:12Z"));

    expect(badge).toMatchObject({
      sunlit: false,
      lead: "Eclipse · sunlight in 8 min 02 s",
      detail: "Exit 14:48:14 UTC",
    });
  });

  it("dates a change on another day", () => {
    const late = { entry: "2026-10-29T00:10:00Z", exit: "2026-10-29T00:45:00Z", duration_s: 2100 };

    expect(illuminationBadge(list(late), false, NOW)).toMatchObject({
      detail: "Entry 29 Oct 00:10:00 UTC",
    });
  });

  it("says when there is no eclipse in the next 24 hours", () => {
    expect(illuminationBadge(list(), false, NOW)).toMatchObject({
      sunlit: true,
      lead: "Sunlit · no eclipse in the next 24 hours",
      detail: null,
    });
  });

  it("keeps counting, marked stale, when Flight Dynamics stops answering", () => {
    expect(illuminationBadge(list(first), true, NOW)).toMatchObject({
      lead: "Sunlit · eclipse in 12 min 50 s",
      detail: "Stale: Flight Dynamics isn't responding. Retrying.",
      stale: true,
    });
  });

  it("predicts while computing or before any answer, and hides with no orbit data", () => {
    expect(illuminationBadge(null, false, NOW)).toEqual({ kind: "predicting" });
    expect(illuminationBadge({ kind: "computing", sim_clock_utc: "" }, false, NOW)).toEqual({
      kind: "predicting",
    });
    expect(
      illuminationBadge(
        { kind: "no_orbit_data", last_attempt: null, next_fetch_at: "2026-10-28T16:00:00Z" },
        false,
        NOW,
      ),
    ).toEqual({ kind: "hidden" });
  });
});
