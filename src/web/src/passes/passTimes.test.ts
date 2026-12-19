import { describe, expect, it } from "vitest";

import type { PassSummary } from "./passesApi";
import {
  formatCountdown,
  formatDuration,
  formatLaterAos,
  formatPassTime,
  isInProgress,
  nextPass,
  passProgress,
  passesInProgress,
  passesStillToEnd,
} from "./passTimes";

const NOW = Date.parse("2026-10-28T14:00:00Z");

function pass(aos: string, los: string): PassSummary {
  return {
    id: `plana-${aos}`,
    station_id: "plana",
    aos,
    los,
    duration_s: (Date.parse(los) - Date.parse(aos)) / 1000,
    max_elevation_deg: 47,
    max_elevation_utc: aos,
    aos_azimuth_deg: 337,
    aos_compass: "NNW",
    los_azimuth_deg: 135,
    los_compass: "SE",
    sunlit_at_aos: true,
    illumination_changes: [],
    maintenance: null,
  };
}

describe("formatDuration", () => {
  it("gives minutes and seconds", () => {
    expect(formatDuration(582)).toBe("9 min 42 s");
    expect(formatDuration(600)).toBe("10 min 0 s");
  });

  it("gives seconds alone under a minute", () => {
    expect(formatDuration(42.4)).toBe("42 s");
  });
});

describe("formatPassTime", () => {
  it("gives the UTC time on the Sim Clock's day", () => {
    expect(formatPassTime("2026-10-28T23:59:59.6Z", NOW)).toBe("23:59:59");
  });

  it("adds the date on another day", () => {
    expect(formatPassTime("2026-10-29T03:14:05Z", NOW)).toBe("29 Oct 03:14:05");
  });
});

describe("a pass's time", () => {
  const plana = pass("2026-10-28T14:00:00Z", "2026-10-28T14:09:42Z");

  it("is in progress from AOS until LOS", () => {
    expect(isInProgress(plana, NOW - 1)).toBe(false);
    expect(isInProgress(plana, NOW)).toBe(true);
    expect(isInProgress(plana, Date.parse(plana.los) - 1)).toBe(true);
    expect(isInProgress(plana, Date.parse(plana.los))).toBe(false);
  });

  it("leaves the list at LOS", () => {
    const later = pass("2026-10-28T15:30:00Z", "2026-10-28T15:38:00Z");

    expect(passesStillToEnd([plana, later], Date.parse(plana.los) - 1)).toEqual([plana, later]);
    expect(passesStillToEnd([plana, later], Date.parse(plana.los))).toEqual([later]);
  });

  it("is halfway through at the midpoint", () => {
    expect(passProgress(plana, NOW + 291_000)).toBeCloseTo(0.5);
    expect(passProgress(plana, NOW - 5000)).toBe(0);
  });
});

describe("formatCountdown", () => {
  it("gives minutes and seconds under an hour", () => {
    expect(formatCountdown(462_000)).toBe("7:42");
    expect(formatCountdown(5_000)).toBe("0:05");
  });

  it("gives hours above an hour", () => {
    expect(formatCountdown(5_025_000)).toBe("1:23:45");
  });

  it("rounds up, so it reads 0:00 only at the moment itself", () => {
    expect(formatCountdown(400)).toBe("0:01");
    expect(formatCountdown(0)).toBe("0:00");
    expect(formatCountdown(-3000)).toBe("0:00");
  });
});

describe("the next pass and the passes in progress", () => {
  const plana = pass("2026-10-28T14:00:00Z", "2026-10-28T14:09:42Z");
  const dubbo = { ...pass("2026-10-28T14:05:00Z", "2026-10-28T14:12:00Z"), station_id: "dubbo" };
  const later = pass("2026-10-28T15:30:00Z", "2026-10-28T15:38:00Z");
  const passes = [plana, dubbo, later];

  it("finds every pass in progress, earliest AOS first", () => {
    const at = Date.parse("2026-10-28T14:06:00Z");

    expect(passesInProgress(passes, at)).toEqual([plana, dubbo]);
    expect(passesInProgress(passes, at, (id) => id === "dubbo")).toEqual([dubbo]);
  });

  it("finds the next AOS after now, not a pass already in progress", () => {
    expect(nextPass(passes, NOW)).toEqual(dubbo);
    expect(nextPass(passes, NOW, (id) => id === "plana")).toEqual(later);
    expect(nextPass(passes, Date.parse(later.aos))).toBeNull();
  });

  it("switches exactly at AOS", () => {
    const aos = Date.parse(dubbo.aos);

    expect(nextPass(passes, aos - 1)).toEqual(dubbo);
    expect(passesInProgress(passes, aos - 1)).toEqual([plana]);
    expect(passesInProgress(passes, aos)).toEqual([plana, dubbo]);
  });

  it("gives a later day's AOS with its date", () => {
    expect(formatLaterAos(pass("2026-10-30T03:14:05Z", "2026-10-30T03:20:00Z"))).toBe(
      "30 Oct 03:14 UTC",
    );
  });
});

describe("the month beside a later day's time", () => {
  it("is named as the browser's own British formatter names it", () => {
    for (let month = 0; month < 12; month += 1) {
      const when = new Date(Date.UTC(2027, month, 5, 3, 14, 5));
      const named = when.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });

      expect(formatPassTime(when.toISOString(), 0)).toBe(`5 ${named} 03:14:05`);
    }
  });
});
