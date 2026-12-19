import { describe, expect, it } from "vitest";

import type { CurrentElementSet, GroundStation } from "../orbit/flightDynamicsApi";
import type { PassList, PassSummary } from "../passes/passesApi";
import type { LimitState, TelemetrySnapshot } from "../telemetry/yamcsApi";
import type { LoggedPass } from "../stations/passLogApi";
import {
  batteryView,
  lastPassRows,
  nextPassView,
  noPassesLoggedText,
  onboardView,
  orbitView,
  overviewSubtitle,
  spacecraftView,
} from "./overviewView";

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
    expect(overviewSubtitle(ELEMENT_SET, "BALKAN-2-SIM")).toBe(
      "BALKAN-2-SIM · LEO 502 km · Sun-synchronous 97.4°",
    );
  });

  it("calls an orbit Sun-synchronous only when its plane keeps up with the Sun", () => {
    // CTC-0's: -2.06474e14 x 6805^-3.5 x cos 45° = -5.6° a day, the other way and too fast.
    const ctc0 = { ...ELEMENT_SET, mean_altitude_km: 427, inclination_deg: 44.971 };

    expect(overviewSubtitle(ctc0, "CTC-0-SIM")).toBe("CTC-0-SIM · LEO 427 km · Inclination 45.0°");
  });

  it("names only the spacecraft without an element set", () => {
    expect(overviewSubtitle(null, "BALKAN-2-SIM")).toBe("BALKAN-2-SIM");
    expect(
      overviewSubtitle(
        { kind: "no_orbit_data", last_attempt: null, next_fetch_at: "x" },
        "BALKAN-2-SIM",
      ),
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

function value(v: number | string, limit: LimitState = "none") {
  return { value: v, generationMs: NOW, limit, warning: null, alarm: null };
}

const SNAPSHOT: TelemetrySnapshot = {
  OBC_MODE: value("NOMINAL"),
  ADCS_MODE: value("SUN"),
  BAT_SOC: value(87.4, "ok"),
  BAT_I: value(0.512, "ok"),
  STORE_COUNT: value(6250),
};

describe("the Spacecraft card", () => {
  it("gives the Mode and ADCS mode with their chips' tones, and the count", () => {
    expect(spacecraftView(SNAPSHOT, 0)).toEqual({
      mode: "NOMINAL",
      modeTone: "nominal",
      adcsMode: "SUN",
      adcsTone: "info",
      safeModeEntries: 0,
    });
  });

  it("is amber in safe mode and in DETUMBLE", () => {
    const safe = { ...SNAPSHOT, OBC_MODE: value("SAFE"), ADCS_MODE: value("DETUMBLE") };
    expect(spacecraftView(safe, 2)).toMatchObject({
      modeTone: "warning",
      adcsTone: "warning",
      safeModeEntries: 2,
    });
  });

  it("has no values before any Telemetry", () => {
    expect(spacecraftView({}, null)).toMatchObject({ mode: null, adcsMode: null });
  });
});

describe("the Battery card", () => {
  it("says CHARGING while current flows in and DISCHARGING while it flows out", () => {
    expect(batteryView(SNAPSHOT)).toEqual({ stateOfCharge: 87, flow: "CHARGING" });
    expect(batteryView({ ...SNAPSHOT, BAT_I: value(-0.974) })).toEqual({
      stateOfCharge: 87,
      flow: "DISCHARGING",
    });
  });

  it("says neither within 0.01 A of zero, as when the battery is full", () => {
    expect(batteryView({ ...SNAPSHOT, BAT_I: value(0) }).flow).toBeNull();
    expect(batteryView({ ...SNAPSHOT, BAT_I: value(0.01) }).flow).toBeNull();
    expect(batteryView({ ...SNAPSHOT, BAT_I: value(-0.01) }).flow).toBeNull();
    expect(batteryView({ ...SNAPSHOT, BAT_I: value(0.011) }).flow).toBe("CHARGING");
  });

  it("has no values before any Telemetry", () => {
    expect(batteryView({})).toEqual({ stateOfCharge: null, flow: null });
  });
});

describe("the Onboard card", () => {
  it("gives the store's fill, the days it holds and the offset, as S5 shows them", () => {
    expect(onboardView(SNAPSHOT, { offsetS: 1.34, measuredAtMs: NOW })).toEqual({
      storeFill: 62,
      line: "4.3 days stored · offset +1.3 s",
    });
  });

  it("says the offset isn't measured before any packet", () => {
    expect(onboardView({}, null)).toEqual({
      storeFill: null,
      line: "Onboard store · offset not measured",
    });
  });
});

describe("the last passes card", () => {
  const svalbard: LoggedPass = {
    station_id: "svalbard",
    station_name: "Svalbard",
    aos: "2026-10-30T11:16:04Z",
    los: "2026-10-30T11:27:46Z",
    frames_received: 1404,
    frames_lost: 3,
    command_frames_sent: 0,
    best_link_margin_db: 17.06,
    best_uplink_margin_db: 31.2,
    cut: false,
  };

  it("gives each Pass's station, AOS, duration, Frames and best margin", () => {
    expect(lastPassRows([svalbard], NOW)).toEqual([
      {
        key: "svalbard-2026-10-30T11:16:04Z",
        stationId: "svalbard",
        station: "Svalbard",
        aos: "11:16:04 UTC",
        duration: "11 min 42 s",
        frames: "1,404 · 3 lost",
        margin: "17.1 dB",
        marginState: "ok",
        marginFill: 17.06 / 20,
        cut: false,
      },
    ]);
  });

  it("dates a Pass from another day, and marks a cut one", () => {
    const yesterday = {
      ...svalbard,
      aos: "2026-10-29T22:01:00Z",
      los: "2026-10-29T22:04:30Z",
      cut: true,
    };
    expect(lastPassRows([yesterday], NOW)[0]).toMatchObject({
      aos: "29 Oct 22:01:00 UTC",
      duration: "3 min 30 s",
      cut: true,
    });
  });

  it("colours the margin bar as S4 does: WARN below 3 dB, ALARM below 0 dB", () => {
    const at = (db: number) => lastPassRows([{ ...svalbard, best_link_margin_db: db }], NOW)[0];
    expect(at(3).marginState).toBe("ok");
    expect(at(2.9).marginState).toBe("warn");
    expect(at(0).marginState).toBe("warn");
    expect(at(-0.1)).toMatchObject({ marginState: "alarm", margin: "-0.1 dB", marginFill: 0 });
    expect(at(25).marginFill).toBe(1);
  });

  it("names the next Pass before any is logged", () => {
    expect(
      noPassesLoggedText({ kind: "next", station: "PLANA", countdown: "1:23:45", line: "" }),
    ).toBe("No passes logged yet. The next is PLANA in 1:23:45.");
    expect(
      noPassesLoggedText({ kind: "in-progress", station: "DUBBO", countdown: "4:42", line: "" }),
    ).toBe("No passes logged yet. One is in progress at DUBBO, LOS in 4:42.");
    expect(noPassesLoggedText({ kind: "message", text: "Predicting passes" })).toBe(
      "No passes logged yet.",
    );
  });
});
