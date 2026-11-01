import { describe, expect, it } from "vitest";

import type { GroundStation, MaintenanceWindow } from "../orbit/flightDynamicsApi";
import type { PassList, PassSummary } from "../passes/passesApi";
import type { Contact, StationLink } from "../telemetry/contactApi";
import {
  formatSigned,
  type GroundStationsInputs,
  groundStationsView,
  liveLinkView,
  marginState,
  primeChangeNotice,
  sbandView,
  skyPlotPassIds,
  type StationCardView,
} from "./groundStationsView";
import type { NoSband } from "../telemetry/contactApi";

const NOW_MS = Date.parse("2026-10-29T09:52:00Z");
const ONLINE = { emulatorLost: false };
const PROVENANCE = { name: "test", url: null };

function station(id: string, name: string): GroundStation {
  return {
    id,
    name,
    location: { latitude_deg: 42.1, longitude_deg: 24.7, approximate: false, source: PROVENANCE },
    altitude: { metres: 160, approximate: false, source: PROVENANCE },
    elevation_mask: { degrees: 5, source: PROVENANCE },
    bands: { names: ["UHF"], source: PROVENANCE },
    uhf_transmit:
      id === "satnogs-4111"
        ? null
        : {
            transmit_power: { watts: 50, source: PROVENANCE },
            antenna_gain: { dbic: 15.5, source: PROVENANCE },
          },
    maintenance_windows: [],
  };
}

const PLANA = station("plana", "Plana");
const PLYACHKA = station("satnogs-4111", "SatNOGS Plyachka");
const HARTEBEESTHOEK = station("hartebeesthoek", "Hartebeesthoek");

const PLANA_LINK: StationLink = {
  station_id: "plana",
  station_name: "Plana",
  elevation_deg: 34.24,
  azimuth_deg: 141.2,
  range_km: 1184.4,
  range_rate_km_s: -5.8213,
  doppler_shift_hz: 7810,
  path_loss_db: 146.0,
  eb_n0_db: 21.61,
  link_margin_db: 7.2,
  frames_received: 312,
  frames_lost: 9,
  uplink: { eb_n0_db: 36.24, link_margin_db: 21.84, command_frames_sent: 2 },
};
const PLYACHKA_LINK: StationLink = {
  ...PLANA_LINK,
  station_id: "satnogs-4111",
  station_name: "SatNOGS Plyachka",
  eb_n0_db: 5.4,
  link_margin_db: -1.2,
  uplink: null,
};

const CONTACT: Contact = {
  kind: "contact",
  utc: "2026-10-29T09:52:00Z",
  links: [PLANA_LINK, PLYACHKA_LINK],
  prime: "plana",
  uplink_station: "plana",
  command_frames_dropped: 0,
  last_passes: [
    {
      station_id: "hartebeesthoek",
      los: "2026-10-29T09:40:00Z",
      frames_received: 480,
      frames_lost: 2,
      command_frames_sent: 0,
    },
  ],
  last_frame: null,
  stations: [
    { station_id: "plana", status: "online", maintenance: null, can_transmit: true },
    { station_id: "satnogs-4111", status: "online", maintenance: null, can_transmit: false },
    { station_id: "hartebeesthoek", status: "online", maintenance: null, can_transmit: true },
  ],
};

const NEXT_PLANA = {
  id: "plana-2",
  station_id: "plana",
  aos: "2026-10-29T11:30:05Z",
  los: "2026-10-29T11:38:00Z",
  max_elevation_deg: 27.04,
  aos_compass: "NW",
  los_compass: "SE",
  maintenance: null,
} as PassSummary;

const PLANA_NOW = {
  ...NEXT_PLANA,
  id: "plana-1",
  aos: "2026-10-29T09:48:00Z",
  los: "2026-10-29T09:57:00Z",
  max_elevation_deg: 41.6,
  aos_compass: "SW",
  los_compass: "NE",
} as PassSummary;

const NEXT_PLANA_SKY_PATH = [
  { utc: "2026-10-29T11:30:05Z", azimuth_deg: 315, elevation_deg: 5 },
  { utc: "2026-10-29T11:38:00Z", azimuth_deg: 135, elevation_deg: 5 },
];

const PASSES: PassList = {
  kind: "passes",
  sim_clock_utc: "2026-10-29T09:52:00Z",
  element_set_epoch: "2026-10-29T00:00:00Z",
  passes: [NEXT_PLANA],
  after_24_hours: [],
};

function inputs(overrides: Partial<GroundStationsInputs> = {}): GroundStationsInputs {
  return {
    stations: [PLANA, PLYACHKA, HARTEBEESTHOEK],
    stationsStatus: "loaded",
    passes: PASSES,
    passesLost: false,
    contact: CONTACT,
    contactLost: false,
    skyPaths: new Map(),
    nowMs: NOW_MS,
    ...overrides,
  };
}

function cards(overrides: Partial<GroundStationsInputs> = {}): StationCardView[] {
  const view = groundStationsView(inputs(overrides));
  if (view.kind !== "cards") throw new Error(`Expected cards, got ${view.kind}`);
  return view.cards;
}

describe("groundStationsView", () => {
  it("loads until the stations and the first contact answer are in", () => {
    expect(groundStationsView(inputs({ stations: [], stationsStatus: "loading" })).kind).toBe(
      "loading",
    );
    expect(groundStationsView(inputs({ contact: null })).kind).toBe("loading");
  });

  it("says so when the station list can't be loaded", () => {
    expect(groundStationsView(inputs({ stations: [], stationsStatus: "unavailable" })).kind).toBe(
      "no-stations",
    );
  });

  it("keeps catalogue order", () => {
    expect(cards().map((card) => card.stationId)).toEqual([
      "plana",
      "satnogs-4111",
      "hartebeesthoek",
    ]);
  });

  it("shows the live link during contact, with the PRIME chip on the Prime station", () => {
    const [plana, plyachka] = cards();
    expect(plana.link).toEqual({
      kind: "live",
      elevation: "34.2°",
      range: "1,184 km",
      rangeRate: "−5.82 km/s",
      ebN0: "21.6 dB",
      linkMargin: "7.2 dB",
      marginState: "ok",
      dopplerShift: "+7.81 kHz",
      frames: "312 received · 9 lost",
      uplink: { linkMargin: "21.8 dB", marginState: "ok", commandFrames: "2 sent" },
      sband: { kind: "none", text: "Not an S-band station" },
    });
    expect(plana.prime).toBe(true);
    expect(plyachka.prime).toBe(false);
    expect(plyachka.link).toMatchObject({ linkMargin: "−1.2 dB", marginState: "alarm" });
  });

  it("puts the UPLINK chip on the uplink station and says Plyachka is receive only", () => {
    const [plana, plyachka, hartebeesthoek] = cards();
    expect([plana.uplink, plyachka.uplink, hartebeesthoek.uplink]).toEqual([true, false, false]);
    expect([plana.receiveOnly, plyachka.receiveOnly, hartebeesthoek.receiveOnly]).toEqual([
      false,
      true,
      false,
    ]);
    expect(plyachka.link).toMatchObject({ uplink: null });
  });

  it("moves the UPLINK chip with the uplink station, and drops it with none in contact", () => {
    const moved = cards({
      contact: { ...CONTACT, uplink_station: "hartebeesthoek" },
    });
    expect(moved.map((card) => card.uplink)).toEqual([false, false, true]);
    const none = cards({ contact: { ...CONTACT, uplink_station: null } });
    expect(none.some((card) => card.uplink)).toBe(false);
  });

  it("keeps Receive only while the emulator is lost: it comes from the catalogue", () => {
    expect(cards({ contact: null, contactLost: true })[1].receiveOnly).toBe(true);
  });

  it("adds the Command Frames sent to the last Pass's totals when there were any", () => {
    const contact = {
      ...CONTACT,
      last_passes: [{ ...CONTACT.last_passes[0], command_frames_sent: 1 }],
    };
    expect(cards({ contact })[2].link).toEqual({
      kind: "totals",
      text: "480 frames, 2 lost · 1 Command Frame sent",
    });
  });

  it("shows the last Pass's totals after LOS", () => {
    const hartebeesthoek = cards()[2];
    expect(hartebeesthoek.link).toEqual({ kind: "totals", text: "480 frames, 2 lost" });
  });

  it("says one frame, not one frames", () => {
    const contact = {
      ...CONTACT,
      last_passes: [{ ...CONTACT.last_passes[0], frames_received: 1, frames_lost: 348 }],
    };
    expect(cards({ contact })[2].link).toEqual({ kind: "totals", text: "1 frame, 348 lost" });
  });

  it("is idle with neither a live link nor totals", () => {
    const contact = { ...CONTACT, links: [], prime: null, last_passes: [] };
    expect(cards({ contact }).map((card) => card.link.kind)).toEqual(["idle", "idle", "idle"]);
  });

  it("gives the next pass's AOS, countdown and maximum elevation", () => {
    expect(cards()[0].nextPass).toEqual({
      kind: "pass",
      aos: "11:30:05 UTC",
      countdown: "in 1:38:05",
      maxElevation: "27.0°",
      greyed: null,
    });
  });

  it("says when a station has no pass in the next 24 hours", () => {
    expect(cards()[1].nextPass).toEqual({
      kind: "none",
      text: "No pass in the next 24 hours",
      greyed: null,
    });
  });

  it("greys the station's own next pass with its reason, and gives the next usable one", () => {
    const window = { start: "2026-10-29T09:00:00Z", end: "2026-10-29T10:30:00Z", reason: "Feed" };
    const greyedNow = { ...PLANA_NOW, maintenance: window };
    const [plana] = cards({ passes: { ...PASSES, passes: [greyedNow, NEXT_PLANA] } });
    expect(plana.nextPass).toEqual({
      kind: "pass",
      aos: "11:30:05 UTC",
      countdown: "in 1:38:05",
      maxElevation: "27.0°",
      greyed: "09:48 UTC pass: Maintenance until 10:30 UTC",
    });
    expect(plana.skyPlot).toMatchObject({ passId: "plana-2", inProgress: false });
  });

  it("keeps the greyed pass's line when no usable pass is left", () => {
    const window = { start: "2026-10-29T11:00:00Z", end: "2026-10-29T12:00:00Z", reason: "Feed" };
    const [plana] = cards({
      passes: { ...PASSES, passes: [{ ...NEXT_PLANA, maintenance: window }] },
    });
    expect(plana.nextPass).toEqual({
      kind: "none",
      text: "No usable pass in the next 24 hours",
      greyed: "11:30 UTC pass: Maintenance until 12:00 UTC",
    });
    expect(plana.skyPlot.kind).toBe("empty");
  });

  it("pauses the next pass, and keeps the live link, while Flight Dynamics is lost", () => {
    const [plana] = cards({ passesLost: true });
    expect(plana.predictionsPaused).toBe(true);
    expect(plana.nextPass.kind).toBe("pass");
    expect(plana.link.kind).toBe("live");
  });

  it("drops every live link and total, and greys the next pass, while the emulator is lost", () => {
    const view = groundStationsView(inputs({ contactLost: true }));
    expect(view).toMatchObject({ kind: "cards", emulatorLost: true });
    if (view.kind !== "cards") return;
    expect(view.cards.map((card) => card.link.kind)).toEqual(["idle", "idle", "idle"]);
    expect(view.cards.some((card) => card.prime)).toBe(false);
    expect(view.cards[0].nextPass).toMatchObject({
      kind: "none",
      text: "No usable pass in the next 24 hours",
      greyed: "11:30 UTC pass: Station offline",
    });
    expect(view.cards[0].skyPlot.kind).toBe("empty");
  });

  it("shows cards without links when the emulator is lost before it ever answered", () => {
    expect(groundStationsView(inputs({ contact: null, contactLost: true })).kind).toBe("cards");
  });
});

const ANTENNA_SERVICE: MaintenanceWindow = {
  start: "2026-10-29T09:30:00Z",
  end: "2026-10-29T12:00:00Z",
  reason: "Antenna service",
};

/** `CONTACT` with Hartebeesthoek in maintenance, so out of contact. */
const HARTEBEESTHOEK_IN_MAINTENANCE: Contact = {
  ...CONTACT,
  last_passes: [],
  stations: [
    CONTACT.stations[0],
    CONTACT.stations[1],
    {
      station_id: "hartebeesthoek",
      status: "maintenance",
      maintenance: ANTENNA_SERVICE,
      can_transmit: true,
    },
  ],
};

function summary(overrides: Partial<GroundStationsInputs> = {}): string {
  const view = groundStationsView(inputs(overrides));
  if (view.kind !== "cards") throw new Error(`Expected cards, got ${view.kind}`);
  return view.summary;
}

describe("Station status", () => {
  it("gives each card its status from the emulator", () => {
    const statuses = cards({ contact: HARTEBEESTHOEK_IN_MAINTENANCE }).map((card) => card.status);
    expect(statuses).toEqual(["online", "online", "maintenance"]);
  });

  it("shows every station Offline while the emulator is lost", () => {
    const statuses = cards({ contactLost: true }).map((card) => card.status);
    expect(statuses).toEqual(["offline", "offline", "offline"]);
  });

  it("follows the emulator when a window starts and ends", () => {
    expect(cards({ contact: HARTEBEESTHOEK_IN_MAINTENANCE })[2].status).toBe("maintenance");
    expect(cards({ contact: CONTACT })[2].status).toBe("online");
  });
});

describe("summary", () => {
  it("counts each status and names the Prime station during contact", () => {
    expect(summary()).toBe("3 online · receiving via PLANA");
    expect(summary({ contact: HARTEBEESTHOEK_IN_MAINTENANCE })).toBe(
      "2 online · 1 maintenance · receiving via PLANA",
    );
  });

  it("names no station outside contact", () => {
    const contact = { ...HARTEBEESTHOEK_IN_MAINTENANCE, links: [], prime: null };
    expect(summary({ contact })).toBe("2 online · 1 maintenance");
  });

  it("leaves out a status no station has", () => {
    const contact: Contact = {
      ...CONTACT,
      links: [],
      prime: null,
      stations: CONTACT.stations.map((entry) => ({
        ...entry,
        status: "maintenance",
        maintenance: ANTENNA_SERVICE,
      })),
    };
    expect(summary({ contact })).toBe("3 maintenance");
  });

  it("counts every station Offline while the emulator is lost", () => {
    expect(summary({ contactLost: true })).toBe("3 offline");
  });
});

describe("maintenance line", () => {
  const withWindows = (...windows: MaintenanceWindow[]) => [
    { ...PLANA, maintenance_windows: windows },
    PLYACHKA,
    HARTEBEESTHOEK,
  ];

  it("says so when a station has no maintenance planned", () => {
    expect(cards()[0].maintenance).toEqual({ kind: "none", text: "No maintenance planned" });
  });

  it("lists the windows of the next 7 days in time order, the running one marked", () => {
    const later = {
      start: "2026-10-30T22:00:00Z",
      end: "2026-10-31T02:30:00Z",
      reason: "Rotator check",
    };
    const [plana] = cards({ stations: withWindows(later, ANTENNA_SERVICE) });
    expect(plana.maintenance).toEqual({
      kind: "planned",
      windows: [
        { when: "29 Oct 09:30–12:00 UTC", reason: "Antenna service", running: true },
        { when: "30 Oct 22:00 – 31 Oct 02:30 UTC", reason: "Rotator check", running: false },
      ],
    });
  });

  it("drops a window once it has ended, and leaves out one more than 7 days away", () => {
    const ended = { ...ANTENNA_SERVICE, end: "2026-10-29T09:52:00Z" };
    const nextWeek = {
      start: "2026-11-05T09:52:00Z",
      end: "2026-11-05T11:00:00Z",
      reason: "Radome repair",
    };
    const justInside = { ...nextWeek, start: "2026-11-05T09:51:00Z", reason: "Feed swap" };
    expect(cards({ stations: withWindows(ended, nextWeek) })[0].maintenance).toEqual({
      kind: "none",
      text: "No maintenance planned",
    });
    expect(cards({ stations: withWindows(justInside) })[0].maintenance).toMatchObject({
      kind: "planned",
      windows: [{ reason: "Feed swap" }],
    });
  });
});

describe("sky plot", () => {
  it("fades the next pass between passes and names where it rises, sets and peaks", () => {
    const hartebeesthoekPasses = {
      ...PASSES,
      passes: [{ ...NEXT_PLANA, station_id: "hartebeesthoek" }],
    };
    const [, , hartebeesthoek] = cards({
      passes: hartebeesthoekPasses,
      skyPaths: new Map([["plana-2", NEXT_PLANA_SKY_PATH]]),
    });
    expect(hartebeesthoek.skyPlot).toEqual({
      kind: "pass",
      passId: "plana-2",
      path: NEXT_PLANA_SKY_PATH,
      inProgress: false,
      spacecraft: null,
      description: "Next pass from NW to SE, highest 27°",
    });
  });

  it("draws the pass in progress with the spacecraft at the emulator's live look angles", () => {
    const [plana] = cards({ passes: { ...PASSES, passes: [PLANA_NOW, NEXT_PLANA] } });
    expect(plana.skyPlot).toEqual({
      kind: "pass",
      passId: "plana-1",
      path: null,
      inProgress: true,
      spacecraft: { azimuth_deg: 141.2, elevation_deg: 34.24 },
      description: "Pass in progress from SW to NE, highest 42°",
    });
  });

  it("has no path until the pass detail is fetched", () => {
    const [plana] = cards();
    expect(plana.skyPlot.kind === "pass" && plana.skyPlot.path).toBeNull();
  });

  it("shows an empty sky when the station has no pass listed", () => {
    const [, plyachka] = cards({ contact: { ...CONTACT, links: [] } });
    expect(plyachka.skyPlot).toEqual({ kind: "empty", description: "Sky plot: no pass to show" });
  });
});

describe("skyPlotPassIds", () => {
  it("asks for each station's current or next pass, and none for a station without one", () => {
    const passes = { ...PASSES, passes: [PLANA_NOW, NEXT_PLANA] };
    expect(skyPlotPassIds(passes, [PLANA, PLYACHKA, HARTEBEESTHOEK], NOW_MS, ONLINE)).toEqual([
      "plana-1",
    ]);
  });

  it("moves on to the next pass once the current one has ended", () => {
    const passes = { ...PASSES, passes: [PLANA_NOW, NEXT_PLANA] };
    const afterLos = Date.parse(PLANA_NOW.los) + 1000;
    expect(skyPlotPassIds(passes, [PLANA], afterLos, ONLINE)).toEqual(["plana-2"]);
  });

  it("asks for nothing before the passes are predicted", () => {
    expect(
      skyPlotPassIds({ kind: "computing", sim_clock_utc: "x" }, [PLANA], NOW_MS, ONLINE),
    ).toEqual([]);
  });
});

describe("marginState", () => {
  it("is OK at exactly 3.0 dB and WARN just below", () => {
    expect(marginState(3.0)).toBe("ok");
    expect(marginState(2.99)).toBe("warn");
  });

  it("is WARN at exactly 0.0 dB and ALARM just below", () => {
    expect(marginState(0.0)).toBe("warn");
    expect(marginState(-0.01)).toBe("alarm");
  });
});

describe("formats", () => {
  it("signs with a true minus and an explicit plus, and never shows −0.00", () => {
    expect(formatSigned(-5.8213, 2)).toBe("−5.82");
    expect(formatSigned(7.81, 2)).toBe("+7.81");
    expect(formatSigned(-0.001, 2)).toBe("0.00");
  });

  it("shows a receding spacecraft's Range rate and Doppler shift", () => {
    const view = liveLinkView({ ...PLANA_LINK, range_rate_km_s: 6.1, doppler_shift_hz: -8190 });
    expect(view.rangeRate).toBe("+6.10 km/s");
    expect(view.dopplerShift).toBe("−8.19 kHz");
  });

  it("shows a negative Eb/N0 with a true minus", () => {
    expect(liveLinkView({ ...PLANA_LINK, eb_n0_db: -2.04 }).ebN0).toBe("−2.0 dB");
  });
});

describe("primeChangeNotice", () => {
  const plyachkaPrime: Contact = { ...CONTACT, prime: "satnogs-4111" };

  it("announces a Prime station that moves from one station to another", () => {
    expect(primeChangeNotice(CONTACT, plyachkaPrime)).toBe("Prime station: SATNOGS PLYACHKA");
  });

  it("gives no notice for the first Prime station of a Pass", () => {
    const noContact = { ...CONTACT, links: [], prime: null };
    expect(primeChangeNotice(noContact, CONTACT)).toBeNull();
    expect(primeChangeNotice(null, CONTACT)).toBeNull();
  });

  it("gives no notice while the Prime station stays the same", () => {
    expect(primeChangeNotice(CONTACT, { ...CONTACT, utc: "2026-10-29T09:52:01Z" })).toBeNull();
  });

  it("gives no notice when contact ends", () => {
    expect(primeChangeNotice(CONTACT, { ...CONTACT, links: [], prime: null })).toBeNull();
  });
});

describe("S-band on a station's card", () => {
  const base = {
    station_id: "hartebeesthoek",
    station_name: "Hartebeesthoek",
    elevation_deg: 40,
    azimuth_deg: 10,
    range_km: 700,
    range_rate_km_s: 1,
    doppler_shift_hz: 0,
    path_loss_db: 140,
    eb_n0_db: 20,
    link_margin_db: 6,
    frames_received: 10,
    frames_lost: 0,
    uplink: null,
  };
  const sband = (noSband: NoSband | null, marginDb = 18.4) => ({
    eb_n0_db: 29,
    link_margin_db: marginDb,
    frames_received: 26_512,
    frames_lost: 41,
    no_sband: noSband,
  });

  it("gives its S-band margin and Frames while S-band comes down", () => {
    expect(sbandView({ ...base, sband: sband(null) })).toEqual({
      kind: "heard",
      linkMargin: "18.4 dB",
      marginState: "ok",
      frames: "26,512 received · 41 lost",
    });
  });

  it("says why none comes, with the margin", () => {
    expect(sbandView({ ...base, sband: sband("transmitter-off") })).toEqual({
      kind: "none",
      text: "Transmitter off · margin 18.4 dB",
    });
    expect(sbandView({ ...base, sband: sband("below-margin", -2.04) })).toEqual({
      kind: "none",
      text: "Below the link margin · margin −2.0 dB",
    });
    expect(sbandView({ ...base, sband: null })).toEqual({
      kind: "none",
      text: "Not an S-band station",
    });
  });
});
