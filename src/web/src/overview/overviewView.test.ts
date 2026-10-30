import { describe, expect, it } from "vitest";

import type { CurrentElementSet, GroundStation } from "../orbit/flightDynamicsApi";
import type { PassList, PassSummary } from "../passes/passesApi";
import { nextPassView, orbitView, overviewSubtitle } from "./overviewView";

const NOW = Date.parse("2026-10-30T14:00:00Z");
const ONLINE = { emulatorLost: false };
const STATIONS = [
  { id: "plana", name: "Plana" },
  { id: "svalbard", name: "Svalbard" },
] as GroundStation[];

function pass(stationId: string, aos: string, los: string): PassSummary {
  return {
    id: `${stationId}-${aos}`,
    station_id: stationId,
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

function list(...passes: PassSummary[]): PassList {
  return {
    kind: "passes",
    sim_clock_utc: "2026-10-30T14:00:00Z",
    element_set_epoch: "2026-10-30T06:12:00Z",
    passes,
    after_24_hours: [],
  };
}

const ELEMENT_SET: CurrentElementSet = {
  kind: "element_set",
  source: "CelesTrak",
  catalogue_number: 69024,
  epoch: "2026-10-29T17:37:24.430656Z",
  fetched_at: "2026-10-30T05:46:48.863000Z",
  age_hours: 18.06,
  staleness: "nominal",
  last_attempt: null,
  next_fetch_at: "2026-10-30T11:47:54Z",
  mean_altitude_km: 501.968,
  inclination_deg: 97.39,
  eccentricity: 0.00014246,
  raan_deg: 198.0827,
  period_min: 94.6569,
};

describe("the overview's subtitle", () => {
  it("gives the mean altitude and inclination from the element set", () => {
    expect(overviewSubtitle(ELEMENT_SET)).toBe("BALKAN-2-SIM · LEO 502 km · Sun-synchronous 97.4°");
  });

  it("names only the spacecraft without an element set", () => {
    expect(overviewSubtitle(null)).toBe("BALKAN-2-SIM");
    expect(
      overviewSubtitle({ kind: "no_orbit_data", last_attempt: null, next_fetch_at: "x" }),
    ).toBe("BALKAN-2-SIM");
  });
});

describe("the Next Pass card", () => {
  const plana = pass("plana", "2026-10-30T13:58:00Z", "2026-10-30T14:07:42Z");
  const svalbard = pass("svalbard", "2026-10-30T13:59:00Z", "2026-10-30T14:09:00Z");
  const later = pass("svalbard", "2026-10-30T15:23:45Z", "2026-10-30T15:33:00Z");

  it("counts down to the next AOS", () => {
    expect(nextPassView(list(later), false, NOW, STATIONS, ONLINE)).toEqual({
      kind: "next",
      station: "SVALBARD",
      countdown: "1:23:45",
      line: "AOS 15:23:45 UTC",
    });
  });

  it("counts down to LOS during a Pass, naming the other stations in contact", () => {
    expect(nextPassView(list(plana, svalbard, later), false, NOW, STATIONS, ONLINE)).toEqual({
      kind: "in-progress",
      station: "PLANA +1",
      countdown: "7:42",
      line: "Pass in progress · LOS 14:07:42 UTC",
    });
  });

  it("skips a Pass in a maintenance window", () => {
    const serviced = {
      ...later,
      maintenance: { start: "2026-10-30T15:00:00Z", end: "2026-10-30T16:00:00Z", reason: "x" },
    };
    const after = pass("plana", "2026-10-30T16:10:00Z", "2026-10-30T16:20:00Z");
    expect(nextPassView(list(serviced, after), false, NOW, STATIONS, ONLINE)).toMatchObject({
      station: "PLANA",
    });
  });

  it("says why there is no Pass to show", () => {
    const message = (text: string) => ({ kind: "message", text });
    expect(nextPassView(null, false, NOW, STATIONS, ONLINE)).toEqual(message("Predicting passes"));
    expect(nextPassView(list(later), true, NOW, STATIONS, ONLINE)).toEqual(
      message("Flight Dynamics isn't responding. Retrying."),
    );
    expect(nextPassView(list(later), false, NOW, STATIONS, { emulatorLost: true })).toEqual(
      message("Stations offline. The emulator isn't responding."),
    );
    expect(nextPassView(list(), false, NOW, STATIONS, ONLINE)).toEqual(
      message("No passes in the next 24 hours"),
    );
    expect(
      nextPassView(
        { kind: "no_orbit_data", last_attempt: null, next_fetch_at: "x" },
        false,
        NOW,
        STATIONS,
        ONLINE,
      ),
    ).toEqual(message("No orbit data yet"));
  });
});

describe("the Orbit card", () => {
  it("gives the element set's mean orbit and its age", () => {
    expect(orbitView(ELEMENT_SET)).toEqual({
      kind: "orbit",
      age: "Element set 18 h old",
      ageTone: "nominal",
      rows: [
        { label: "Altitude", value: "502.0 km" },
        { label: "Inclination", value: "97.39°" },
        { label: "Period", value: "94.66 min" },
        { label: "Eccentricity", value: "0.00014" },
        { label: "RAAN", value: "198.08°" },
      ],
    });
  });

  it("gives an old element set's age in days", () => {
    expect(orbitView({ ...ELEMENT_SET, age_hours: 55, staleness: "alarm" })).toMatchObject({
      age: "Element set 2.3 days old",
      ageTone: "alarm",
    });
  });

  it("loads, then says when there is no orbit data", () => {
    expect(orbitView(null)).toEqual({ kind: "loading" });
    expect(orbitView({ kind: "no_orbit_data", last_attempt: null, next_fetch_at: "x" })).toEqual({
      kind: "message",
      text: "No orbit data yet",
    });
  });
});
