import { describe, expect, it } from "vitest";

import type { Contact } from "../telemetry/contactApi";
import { stationStatus, stationStatusLine } from "./stationStatus";

const NOW_MS = Date.parse("2026-10-29T09:52:00Z");
const ANTENNA_SERVICE = {
  start: "2026-10-29T09:30:00Z",
  end: "2026-10-29T14:00:00Z",
  reason: "Antenna service",
};

const CONTACT: Contact = {
  kind: "contact",
  utc: "2026-10-29T09:52:00Z",
  links: [],
  prime: null,
  uplink_station: null,
  command_frames_dropped: 0,
  last_passes: [],
  last_frame: null,
  stations: [
    { station_id: "plana", status: "online", maintenance: null, can_transmit: true },
    {
      station_id: "hartebeesthoek",
      status: "maintenance",
      maintenance: ANTENNA_SERVICE,
      can_transmit: true,
    },
  ],
};

describe("stationStatus", () => {
  it("is unknown before the emulator's first answer", () => {
    expect(stationStatus("plana", null, false)).toEqual({ kind: "unknown" });
  });

  it("is online or maintenance, with the window, as the emulator reports it", () => {
    expect(stationStatus("plana", CONTACT, false)).toEqual({ kind: "online" });
    expect(stationStatus("hartebeesthoek", CONTACT, false)).toEqual({
      kind: "maintenance",
      window: ANTENNA_SERVICE,
    });
  });

  it("is Offline for every station while the emulator is lost, whatever it said last", () => {
    expect(stationStatus("plana", CONTACT, true)).toEqual({ kind: "offline" });
    expect(stationStatus("hartebeesthoek", CONTACT, true)).toEqual({ kind: "offline" });
    expect(stationStatus("plana", null, true)).toEqual({ kind: "offline" });
  });

  it("is unknown for a station the emulator doesn't list", () => {
    expect(stationStatus("dubbo", CONTACT, false)).toEqual({ kind: "unknown" });
  });
});

describe("stationStatusLine", () => {
  it("gives the word, with the window's end and reason in maintenance", () => {
    expect(stationStatusLine({ kind: "online" }, NOW_MS)).toBe("Online");
    expect(stationStatusLine({ kind: "maintenance", window: ANTENNA_SERVICE }, NOW_MS)).toBe(
      "Maintenance until 14:00 UTC: Antenna service",
    );
  });

  it("gives the cause when Offline, and nothing while unknown", () => {
    expect(stationStatusLine({ kind: "offline" }, NOW_MS)).toBe(
      "Offline: the Ground Station Emulator isn't responding",
    );
    expect(stationStatusLine({ kind: "unknown" }, NOW_MS)).toBeNull();
  });
});

describe("a station out in a Scenario run", () => {
  const out: Contact = {
    ...CONTACT,
    stations: [
      {
        station_id: "dubbo",
        status: "offline",
        maintenance: null,
        offline_until: "2026-10-29T14:00:00Z",
        can_transmit: true,
      },
    ],
  };

  it("is Offline until the outage ends, on its own", () => {
    const status = stationStatus("dubbo", out, false);

    expect(status).toEqual({ kind: "offline", until: "2026-10-29T14:00:00Z" });
    expect(stationStatusLine(status, NOW_MS)).toBe("Offline until 14:00 UTC");
    expect(stationStatus("plana", out, false)).toEqual({ kind: "unknown" });
  });
});
