import { describe, expect, it } from "vitest";

import type { PassSummary } from "./passesApi";
import { formatGreyedReason, greyedReason, usablePasses } from "./passGreying";

const NOW = Date.parse("2026-10-29T12:00:00Z");
const ONLINE = { emulatorLost: false };
const OFFLINE = { emulatorLost: true };
const ANTENNA_SERVICE = {
  start: "2026-10-29T13:30:00Z",
  end: "2026-10-29T14:00:00Z",
  reason: "Antenna service",
};

function pass(id: string, maintenance: PassSummary["maintenance"]): PassSummary {
  return {
    id,
    station_id: "plana",
    aos: "2026-10-29T13:52:00Z",
    los: "2026-10-29T14:03:00Z",
    duration_s: 660,
    max_elevation_deg: 41.2,
    max_elevation_utc: "2026-10-29T13:57:30Z",
    aos_azimuth_deg: 337,
    aos_compass: "NNW",
    los_azimuth_deg: 135,
    los_compass: "SE",
    sunlit_at_aos: true,
    illumination_changes: [],
    maintenance,
  };
}

describe("greyedReason", () => {
  it("greys a pass that overlaps a maintenance window, until the window ends", () => {
    expect(greyedReason(pass("a", ANTENNA_SERVICE), ONLINE)).toEqual({
      kind: "maintenance",
      until: "2026-10-29T14:00:00Z",
    });
  });

  it("leaves a pass without a window usable", () => {
    expect(greyedReason(pass("a", null), ONLINE)).toBeNull();
  });

  it("greys every pass as Station offline while the emulator is lost, before any window", () => {
    expect(greyedReason(pass("a", null), OFFLINE)).toEqual({ kind: "offline" });
    expect(greyedReason(pass("b", ANTENNA_SERVICE), OFFLINE)).toEqual({ kind: "offline" });
  });
});

describe("usablePasses", () => {
  it("drops the greyed passes and keeps the order of the rest", () => {
    const passes = [pass("a", null), pass("b", ANTENNA_SERVICE), pass("c", null)];
    expect(usablePasses(passes, ONLINE).map((each) => each.id)).toEqual(["a", "c"]);
  });

  it("keeps none while the emulator is lost", () => {
    expect(usablePasses([pass("a", null)], OFFLINE)).toEqual([]);
  });
});

describe("formatGreyedReason", () => {
  it("gives the window's end as a time of day on the Sim Clock's day", () => {
    expect(formatGreyedReason({ kind: "maintenance", until: ANTENNA_SERVICE.end }, NOW)).toBe(
      "Maintenance until 14:00 UTC",
    );
  });

  it("puts the date before the time when the window ends on another day", () => {
    expect(formatGreyedReason({ kind: "maintenance", until: "2026-10-30T02:30:00Z" }, NOW)).toBe(
      "Maintenance until 30 Oct 02:30 UTC",
    );
  });

  it("says Station offline for an offline station", () => {
    expect(formatGreyedReason({ kind: "offline" }, NOW)).toBe("Station offline");
  });
});
