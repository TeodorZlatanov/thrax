import { describe, expect, it } from "vitest";

import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassList, PassSummary } from "./passesApi";
import { crossedPassEvents, passStatus } from "./passStatus";

const NOW = Date.parse("2026-10-28T14:00:00Z");
const ONLINE = { emulatorLost: false };
const OFFLINE = { emulatorLost: true };
const STATIONS = [
  { id: "plana", name: "Plana" },
  { id: "satnogs-4111", name: "SatNOGS Plyachka" },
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
    sim_clock_utc: "2026-10-28T14:00:00Z",
    element_set_epoch: "2026-10-28T06:12:00Z",
    passes,
    after_24_hours: [],
  };
}

const plana = pass("plana", "2026-10-28T13:58:00Z", "2026-10-28T14:07:42Z");
const satnogs = pass("satnogs-4111", "2026-10-28T13:58:01Z", "2026-10-28T14:07:41Z");
const later = pass("plana", "2026-10-28T15:23:45Z", "2026-10-28T15:33:00Z");
const ANTENNA_SERVICE = {
  start: "2026-10-28T13:00:00Z",
  end: "2026-10-28T15:00:00Z",
  reason: "Antenna service",
};
const planaInMaintenance = { ...plana, maintenance: ANTENNA_SERVICE };
const satnogsLater = pass("satnogs-4111", "2026-10-28T14:30:00Z", "2026-10-28T14:40:00Z");

describe("the pass status pill", () => {
  it("names the pass in progress and the time to LOS", () => {
    expect(passStatus(list(plana, later), false, NOW, STATIONS, ONLINE)).toEqual({
      tone: "nominal",
      lead: "Pass in progress",
      detail: "PLANA · LOS in 7:42",
    });
  });

  it("names the earliest of two passes in progress and adds +1", () => {
    expect(passStatus(list(plana, satnogs), false, NOW, STATIONS, ONLINE).detail).toBe(
      "PLANA +1 · LOS in 7:42",
    );
  });

  it("counts down to the next pass otherwise", () => {
    const afterLos = Date.parse(plana.los);

    expect(passStatus(list(plana, later), false, afterLos, STATIONS, ONLINE)).toEqual({
      tone: "idle",
      lead: "Next pass",
      detail: "PLANA in 1:16:03",
    });
  });

  it("doesn't call a greyed pass in progress, and names a usable one instead", () => {
    expect(passStatus(list(planaInMaintenance, satnogs), false, NOW, STATIONS, ONLINE)).toEqual({
      tone: "nominal",
      lead: "Pass in progress",
      detail: "SATNOGS PLYACHKA · LOS in 7:41",
    });
  });

  it("skips a greyed pass in progress and counts down to the next usable one", () => {
    expect(
      passStatus(list(planaInMaintenance, satnogsLater), false, NOW, STATIONS, ONLINE),
    ).toEqual({
      tone: "idle",
      lead: "Next pass",
      detail: "SATNOGS PLYACHKA in 30:00",
    });
  });

  it("skips a greyed next pass", () => {
    const beforeAos = Date.parse(plana.aos) - 60_000;
    expect(
      passStatus(list(planaInMaintenance, satnogsLater, later), false, beforeAos, STATIONS, ONLINE)
        .detail,
    ).toBe("SATNOGS PLYACHKA in 33:00");
  });

  it("says when there is nothing to count down to", () => {
    expect(passStatus(list(), false, NOW, STATIONS, ONLINE).lead).toBe(
      "No passes in the next 24 hours",
    );
    expect(passStatus(null, false, NOW, STATIONS, ONLINE).lead).toBe("Predicting passes");
    expect(
      passStatus({ kind: "computing", sim_clock_utc: "" }, false, NOW, STATIONS, ONLINE).lead,
    ).toBe("Predicting passes");
  });

  it("is amber and paused when Flight Dynamics stops answering", () => {
    expect(passStatus(list(plana), true, NOW, STATIONS, ONLINE)).toEqual({
      tone: "warning",
      lead: "Predictions paused",
      detail: null,
    });
  });

  it("says Stations offline in red when the emulator stops answering, not the next pass", () => {
    expect(passStatus(list(plana, later), false, NOW, STATIONS, OFFLINE)).toEqual({
      tone: "alarm",
      lead: "Stations offline",
      detail: null,
    });
  });
});

describe("pass notices", () => {
  it("fire when the Sim Clock crosses an AOS or a LOS", () => {
    const aos = Date.parse(later.aos);
    const los = Date.parse(later.los);

    expect(crossedPassEvents([later], aos - 1000, aos, STATIONS, ONLINE)).toEqual([
      { id: `${later.id}-aos`, kind: "started", text: "Pass started · PLANA" },
    ]);
    expect(crossedPassEvents([later], los - 1000, los, STATIONS, ONLINE)).toEqual([
      { id: `${later.id}-los`, kind: "ended", text: "Pass ended · PLANA" },
    ]);
  });

  it("don't fire between AOS and LOS, or for times already passed", () => {
    expect(crossedPassEvents([plana], NOW, NOW + 1000, STATIONS, ONLINE)).toEqual([]);
    expect(
      crossedPassEvents([later], Date.parse(later.aos), NOW + 7_200_000, STATIONS, ONLINE),
    ).toEqual([{ id: `${later.id}-los`, kind: "ended", text: "Pass ended · PLANA" }]);
  });

  it("don't fire for a greyed pass", () => {
    const aos = Date.parse(plana.aos);
    expect(crossedPassEvents([planaInMaintenance], aos - 1000, aos, STATIONS, ONLINE)).toEqual([]);
    const laterAos = Date.parse(later.aos);
    expect(crossedPassEvents([later], laterAos - 1000, laterAos, STATIONS, OFFLINE)).toEqual([]);
  });

  it("come in time order when two passes cross in one step", () => {
    const notices = crossedPassEvents(
      [satnogs, plana],
      NOW + 460_000,
      NOW + 463_000,
      STATIONS,
      ONLINE,
    );

    expect(notices.map((notice) => notice.text)).toEqual([
      "Pass ended · SATNOGS PLYACHKA",
      "Pass ended · PLANA",
    ]);
  });
});
