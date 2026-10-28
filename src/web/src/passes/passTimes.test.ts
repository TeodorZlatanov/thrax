import { describe, expect, it } from "vitest";

import type { PassSummary } from "./passesApi";
import {
  formatDuration,
  formatPassTime,
  isInProgress,
  passProgress,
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
