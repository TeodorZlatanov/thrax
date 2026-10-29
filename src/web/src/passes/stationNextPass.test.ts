import { describe, expect, it } from "vitest";

import type { PassList, PassSummary } from "./passesApi";
import { stationNextPassLine } from "./stationNextPass";

const NOW = Date.parse("2026-10-28T14:00:00Z");
const ONLINE = { emulatorLost: false };
const OFFLINE = { emulatorLost: true };

function pass(stationId: string, aos: string, los: string): PassSummary {
  return {
    id: `${stationId}-${aos}`,
    station_id: stationId,
    aos,
    los,
    duration_s: (Date.parse(los) - Date.parse(aos)) / 1000,
    max_elevation_deg: 47.04,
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

const answer: PassList = {
  kind: "passes",
  sim_clock_utc: "2026-10-28T14:00:00Z",
  element_set_epoch: "2026-10-28T06:12:00Z",
  passes: [
    pass("plana", "2026-10-28T13:58:00Z", "2026-10-28T14:03:10Z"),
    pass("plana", "2026-10-28T15:23:45Z", "2026-10-28T15:33:00Z"),
  ],
  after_24_hours: [
    {
      station_id: "dubbo",
      next_pass: pass("dubbo", "2026-10-30T03:14:05Z", "2026-10-30T03:20:00Z"),
    },
    { station_id: "svalbard", next_pass: null },
  ],
};

describe("a station card's next pass", () => {
  it("counts down to LOS during a pass", () => {
    expect(stationNextPassLine(answer, "plana", NOW, ONLINE)).toBe("In progress · LOS in 3:10");
  });

  it("gives the next AOS, its maximum elevation and a countdown", () => {
    const afterLos = Date.parse("2026-10-28T14:03:10Z");

    expect(stationNextPassLine(answer, "plana", afterLos, ONLINE)).toBe(
      "15:23:45 UTC · max 47.0° · in 1:20:35",
    );
  });

  it("skips a greyed pass", () => {
    const window = {
      start: "2026-10-28T13:00:00Z",
      end: "2026-10-28T14:30:00Z",
      reason: "Antenna service",
    };
    const [inProgress, later] = answer.passes;
    const greyed = { ...answer, passes: [{ ...inProgress, maintenance: window }, later] };

    expect(stationNextPassLine(greyed, "plana", NOW, ONLINE)).toBe(
      "15:23:45 UTC · max 47.0° · in 1:23:45",
    );
  });

  it("gives the first pass after 24 hours when none is sooner", () => {
    expect(stationNextPassLine(answer, "dubbo", NOW, ONLINE)).toBe(
      "None in the next 24 hours. Next: 30 Oct 03:14 UTC",
    );
    expect(stationNextPassLine(answer, "svalbard", NOW, ONLINE)).toBe("None in the next 7 days");
  });

  it("doesn't name the first pass after 24 hours when it is greyed", () => {
    const window = {
      start: "2026-10-30T03:00:00Z",
      end: "2026-10-30T04:00:00Z",
      reason: "Antenna service",
    };
    const greyedLater = {
      ...answer,
      after_24_hours: [
        {
          station_id: "dubbo",
          next_pass: {
            ...pass("dubbo", "2026-10-30T03:14:05Z", "2026-10-30T03:20:00Z"),
            maintenance: window,
          },
        },
      ],
    };

    expect(stationNextPassLine(greyedLater, "dubbo", NOW, ONLINE)).toBe(
      "None in the next 24 hours",
    );
  });

  it("says no pass is usable while the emulator is lost", () => {
    expect(stationNextPassLine(answer, "plana", NOW, OFFLINE)).toBe(
      "None usable in the next 24 hours",
    );
    expect(stationNextPassLine(answer, "dubbo", NOW, OFFLINE)).toBe("None in the next 24 hours");
  });

  it("says why there is nothing yet", () => {
    expect(stationNextPassLine(null, "plana", NOW, ONLINE)).toBe("Predicting passes");
    expect(
      stationNextPassLine(
        { kind: "no_orbit_data", last_attempt: null, next_fetch_at: "2026-10-28T15:00:00Z" },
        "plana",
        NOW,
        ONLINE,
      ),
    ).toBe("No orbit data yet");
  });
});
