import { describe, expect, it } from "vitest";

import type { Track } from "../flightDynamicsApi";
import { ringAt, splitTrack } from "./track";

const T0 = Date.parse("2026-10-28T12:00:00Z");

function point(secondsFromT0: number, longitude: number) {
  return {
    utc: new Date(T0 + secondsFromT0 * 1000).toISOString(),
    latitude_deg: 0,
    longitude_deg: longitude,
  };
}

const track: Track = {
  kind: "track",
  sim_clock_utc: new Date(T0).toISOString(),
  offset_s: 0,
  computed_for_utc: new Date(T0).toISOString(),
  element_set_epoch: "2026-10-27T23:00:01Z",
  step_s: 30,
  ground_track: [point(-60, -2), point(-30, -1), point(0, 0), point(30, 1), point(60, 2)],
  orbit_path: [0, 10, 20, 30].map((longitude) => ({
    latitude_deg: 0,
    longitude_deg: longitude,
    altitude_km: 500,
  })),
};

describe("splitTrack", () => {
  it("splits the track at the marker, which ends the past and starts the future", () => {
    const marker = { utcMs: T0 + 40_000, longitudeDeg: 1.3, latitudeDeg: 0 };

    const { past, future } = splitTrack(track.ground_track, marker);

    expect(past).toEqual([
      [-2, 0],
      [-1, 0],
      [0, 0],
      [1, 0],
      [1.3, 0],
    ]);
    expect(future).toEqual([
      [1.3, 0],
      [2, 0],
    ]);
  });

  it("keeps the whole track in the past when the marker is past its end", () => {
    const marker = { utcMs: T0 + 90_000, longitudeDeg: 3, latitudeDeg: 0 };

    const { past, future } = splitTrack(track.ground_track, marker);

    expect(past.at(-1)).toEqual([3, 0]);
    expect(future).toEqual([[3, 0]]);
  });
});

describe("ringAt", () => {
  it("starts the trail where the marker is now, along the ring", () => {
    expect(ringAt(track, T0).trailStart).toBe(0);
    expect(ringAt(track, T0 + 61_000).trailStart).toBe(2);
  });

  it("turns the ring west with the Earth for the time since it was computed", () => {
    // The Earth turns 360 degrees in one sidereal day, 86 164 s.
    const ring = ringAt(track, T0 + 86_164.0905 * 1000 * (10 / 360));

    expect(ring.points[1].longitudeDeg).toBeCloseTo(0);
    expect(ring.points[1].altitudeKm).toBe(500);
  });
});
