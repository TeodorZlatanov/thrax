import { describe, expect, it } from "vitest";

import type { PassSummary } from "../passes/passesApi";
import type { Contact } from "./contactApi";
import { parseContact } from "./contactApi";
import { BATCH_GET_BODY, PARAMETERS } from "./parameters";
import {
  adcsModeTone,
  formatUptime,
  formatValue,
  gaugeFill,
  heaterModeTone,
  heaterView,
  LATE_AFTER_MS,
  modeView,
  storeFill,
  type TelemetryInputs,
  telemetryView,
} from "./telemetryView";
import type { TelemetrySnapshot } from "./yamcsApi";

const PACKET_MS = Date.parse("2026-10-29T14:32:07Z");
const SNAPSHOT: TelemetrySnapshot = {
  BAT_SOC: { value: 87.25, generationMs: PACKET_MS, limit: "ok", warning: null, alarm: null },
};
const LINK = {
  elevation_deg: 23.1,
  azimuth_deg: 141.2,
  range_km: 1184,
  range_rate_km_s: -5.82,
  doppler_shift_hz: 7810,
  path_loss_db: 146.0,
  eb_n0_db: 21.6,
  frames_received: 312,
  frames_lost: 0,
};
const PLANA = {
  ...LINK,
  station_id: "plana",
  station_name: "Plana",
  link_margin_db: 7.2,
  uplink: { eb_n0_db: 36.2, link_margin_db: 21.8, command_frames_sent: 0 },
};
const PLYACHKA = {
  ...LINK,
  station_id: "satnogs-4111",
  station_name: "SatNOGS Plyachka",
  link_margin_db: -6.0,
  uplink: null,
};
const IN_CONTACT: Contact = {
  kind: "contact",
  utc: "2026-10-29T14:32:08Z",
  links: [PLANA, PLYACHKA],
  prime: "plana",
  uplink_station: "plana",
  command_frames_dropped: 0,
  last_passes: [],
  last_frame: { utc: "2026-10-29T14:32:07Z", station_id: "plana", station_name: "Plana" },
  stations: [
    { station_id: "plana", status: "online", maintenance: null, can_transmit: true },
    {
      station_id: "satnogs-4111",
      can_transmit: false,
      status: "maintenance",
      maintenance: {
        start: "2026-10-29T14:00:00Z",
        end: "2026-10-29T16:00:00Z",
        reason: "Antenna service",
      },
    },
  ],
};
const OUT_OF_CONTACT: Contact = {
  ...IN_CONTACT,
  links: [],
  prime: null,
  uplink_station: null,
  last_passes: [
    {
      station_id: "plana",
      los: "2026-10-29T14:40:00Z",
      frames_received: 312,
      frames_lost: 9,
      command_frames_sent: 0,
    },
  ],
};
const NEXT_PASS = {
  id: "plana-1",
  station_id: "plana",
  aos: "2026-10-29T15:55:52Z",
  los: "2026-10-29T16:05:00Z",
  maintenance: null,
} as PassSummary;

function inputs(overrides: Partial<TelemetryInputs>): TelemetryInputs {
  return {
    snapshot: SNAPSHOT,
    yamcsLost: false,
    contact: IN_CONTACT,
    contactLost: false,
    passes: [NEXT_PASS],
    stationNames: new Map([["plana", "Plana"]]),
    nowMs: PACKET_MS + 1000,
    ...overrides,
  };
}

describe("the Telemetry screen's state", () => {
  it("is loading until Yamcs first answers, and unreachable if it never does", () => {
    expect(telemetryView(inputs({ snapshot: null })).kind).toBe("loading");
    expect(telemetryView(inputs({ snapshot: null, yamcsLost: true })).kind).toBe("unreachable");
  });

  it("names the next AOS before any telemetry has arrived", () => {
    expect(telemetryView(inputs({ snapshot: {}, contact: OUT_OF_CONTACT }))).toEqual({
      kind: "no-telemetry",
      nextAos: "PLANA in 1:23:44",
    });
  });

  it("is receiving during a pass, through the Prime station", () => {
    const view = telemetryView(inputs({}));

    expect(view).toMatchObject({ kind: "values", receiving: true, late: false, paused: false });
    expect(view.kind === "values" && view.headline).toBe(
      "Real-time · 1 packet/s · receiving via PLANA",
    );
  });

  it("names the Prime station even when it isn't first in the catalogue", () => {
    const view = telemetryView(inputs({ contact: { ...IN_CONTACT, prime: "satnogs-4111" } }));

    expect(view.kind === "values" && view.headline).toBe(
      "Real-time · 1 packet/s · receiving via SATNOGS PLYACHKA",
    );
  });

  it("is late once the last packet is 5 s old during a pass", () => {
    const justBefore = telemetryView(inputs({ nowMs: PACKET_MS + LATE_AFTER_MS - 1 }));
    const atFive = telemetryView(inputs({ nowMs: PACKET_MS + LATE_AFTER_MS }));

    expect(justBefore.kind === "values" && justBefore.late).toBe(false);
    expect(atFive.kind === "values" && atFive.late).toBe(true);
  });

  it("between passes gives the last frame and the next AOS", () => {
    const view = telemetryView(inputs({ contact: OUT_OF_CONTACT, nowMs: PACKET_MS + 60_000 }));

    expect(view).toMatchObject({ kind: "values", receiving: false, late: false });
    expect(view.kind === "values" && view.headline).toBe(
      "Last frame 14:32:07 UTC via PLANA · next AOS PLANA in 1:22:45",
    );
  });

  it("skips a greyed pass for the next AOS", () => {
    const greyed = {
      ...NEXT_PASS,
      id: "dubbo-1",
      station_id: "dubbo",
      aos: "2026-10-29T15:00:00Z",
      maintenance: { start: "2026-10-29T14:50:00Z", end: "2026-10-29T15:30:00Z", reason: "Feed" },
    };
    const view = telemetryView(
      inputs({ contact: OUT_OF_CONTACT, nowMs: PACKET_MS + 60_000, passes: [greyed, NEXT_PASS] }),
    );

    expect(view.kind === "values" && view.headline).toBe(
      "Last frame 14:32:07 UTC via PLANA · next AOS PLANA in 1:22:45",
    );
  });

  it("leaves out the station and the next AOS when the emulator isn't answering", () => {
    const view = telemetryView(inputs({ contactLost: true, nowMs: PACKET_MS + 60_000 }));

    // Every station is Offline, so every pass is greyed and none is the next AOS.
    expect(view.kind === "values" && view.headline).toBe("Last frame 14:32:07 UTC");
  });

  it("is paused, not receiving, when Yamcs stops answering", () => {
    expect(telemetryView(inputs({ yamcsLost: true }))).toMatchObject({
      receiving: false,
      paused: true,
    });
  });
});

describe("formatting", () => {
  it("gives uptime in days, hours and minutes", () => {
    expect(formatUptime(15_495_385)).toBe("179 d 08 h 16 min");
    expect(formatUptime(59)).toBe("0 d 00 h 00 min");
  });

  it("gives a value with its unit, or the enumeration's label", () => {
    const value = SNAPSHOT.BAT_SOC;

    expect(formatValue(value, 1, "%", "BAT_SOC")).toBe("87.3 %");
    expect(formatValue({ ...value, value: "NOMINAL" }, 0, "", "OBC_MODE")).toBe("NOMINAL");
    expect(formatValue({ ...value, value: 360 }, 0, "", "HK_COUNT")).toBe("360");
  });

  it("fills a gauge in proportion, kept within its scale", () => {
    expect(gaugeFill(15.5, 0, 30)).toBeCloseTo(0.5167, 3);
    expect(gaugeFill(-1, 0, 30)).toBe(0);
    expect(gaugeFill(99, 0, 40)).toBe(1);
  });
});

describe("the emulator's contact answer", () => {
  it("is read as it is", () => {
    expect(parseContact(IN_CONTACT)).toEqual(IN_CONTACT);
  });

  it("refuses an answer that isn't one", () => {
    expect(() => parseContact({ kind: "passes" })).toThrow();
    expect(() => parseContact({ ...IN_CONTACT, utc: "soon" })).toThrow();
    expect(() => parseContact({ ...IN_CONTACT, links: undefined })).toThrow();
    expect(() => parseContact({ ...IN_CONTACT, last_passes: undefined })).toThrow();
    expect(() => parseContact({ ...IN_CONTACT, prime: 3 })).toThrow();
    expect(() => parseContact({ ...IN_CONTACT, stations: undefined })).toThrow();
    expect(() => parseContact({ ...IN_CONTACT, uplink_station: 3 })).toThrow();
    expect(() => parseContact({ ...IN_CONTACT, command_frames_dropped: undefined })).toThrow();
    const [plana] = IN_CONTACT.stations;
    expect(() =>
      parseContact({ ...IN_CONTACT, stations: [{ ...plana, can_transmit: undefined }] }),
    ).toThrow();
  });

  it("refuses a Station status it doesn't know, or maintenance without its window", () => {
    const [plana, plyachka] = IN_CONTACT.stations;
    expect(() =>
      parseContact({ ...IN_CONTACT, stations: [{ ...plana, status: "offline" }] }),
    ).toThrow();
    expect(() =>
      parseContact({ ...IN_CONTACT, stations: [{ ...plyachka, maintenance: null }] }),
    ).toThrow();
    expect(() =>
      parseContact({
        ...IN_CONTACT,
        stations: [{ ...plyachka, maintenance: { ...plyachka.maintenance, end: "later" } }],
      }),
    ).toThrow();
  });
});

function value(value: number | string) {
  return { value, generationMs: PACKET_MS, limit: "none" as const, warning: null, alarm: null };
}

describe("safe mode on the Telemetry screen", () => {
  const SAFE: TelemetrySnapshot = {
    ...SNAPSHOT,
    OBC_MODE: value("SAFE"),
    SAFE_REASON: value("LOW_CHARGE"),
    SAFE_SINCE: value("2026-10-29T03:14:00.000Z"),
    HK_INTERVAL: value(10),
  };

  it("gives the Mode chip, and in safe mode why and since when", () => {
    expect(modeView({ ...SNAPSHOT, OBC_MODE: value("NOMINAL") })).toEqual({ mode: "NOMINAL" });
    expect(modeView(SAFE)).toEqual({
      mode: "SAFE",
      line: "Safe mode since 03:14 UTC · State of charge below 20%",
    });
    expect(modeView({ ...SAFE, SAFE_REASON: value("WATCHDOG") })).toMatchObject({
      line: "Safe mode since 03:14 UTC · no valid Command for 48 h",
    });
    expect(modeView({ ...SAFE, SAFE_REASON: value("COMMANDED") })).toMatchObject({
      line: "Safe mode since 03:14 UTC · commanded",
    });
    expect(modeView(SNAPSHOT)).toBeNull();
  });

  it("says 1 packet/10 s, and isn't late between packets 10 s apart", () => {
    const view = telemetryView(inputs({ snapshot: SAFE, nowMs: PACKET_MS + 9500 }));

    expect(view).toMatchObject({ kind: "values", late: false });
    expect(view.kind === "values" && view.headline).toBe(
      "Real-time · 1 packet/10 s · receiving via PLANA",
    );
    const overdue = telemetryView(inputs({ snapshot: SAFE, nowMs: PACKET_MS + 14_000 }));
    expect(overdue).toMatchObject({ late: true });
  });
});

describe("a pass with the transmitter off", () => {
  it("says so instead of receiving, and greys the values", () => {
    const snapshot = { ...SNAPSHOT, TX_STATE: value("OFF") };

    const view = telemetryView(inputs({ snapshot }));

    expect(view).toMatchObject({ kind: "values", receiving: false, transmitterOff: true });
    expect(view.kind === "values" && view.headline).toBe(
      "In contact with PLANA · transmitter off, no telemetry.",
    );
  });

  it("isn't claimed between passes", () => {
    const snapshot = { ...SNAPSHOT, TX_STATE: value("OFF") };

    expect(telemetryView(inputs({ snapshot, contact: OUT_OF_CONTACT }))).toMatchObject({
      transmitterOff: false,
    });
  });
});

describe("the Onboard store's fill", () => {
  it("gives the percentage of a week and the days recorded", () => {
    expect(storeFill(6250)).toEqual({ text: "62% · 4.3 days", fraction: 6250 / 10_080 });
    expect(storeFill(0)).toEqual({ text: "0% · 0.0 days", fraction: 0 });
    expect(storeFill(10_080)).toEqual({ text: "100% · 7.0 days", fraction: 1 });
  });

  it("is what the latest values card shows for STORE_COUNT", () => {
    expect(formatValue({ value: 6250 }, 0, "", "STORE_COUNT")).toBe("62% · 4.3 days");
  });
});

describe("the Power group", () => {
  it("lists the four loads by subsystem after Bus load, each in W to 2 decimals", () => {
    const power = PARAMETERS.filter((parameter) => parameter.group === "Power");

    expect(power.map((parameter) => parameter.name)).toEqual([
      "BAT_SOC",
      "BAT_V",
      "BAT_I",
      "SA_P",
      "SA_I",
      "BUS_P",
      "OBC_P",
      "ADCS_P",
      "UHF_P",
      "HEATER_P",
    ]);
    for (const load of power.slice(6)) {
      expect(load).toMatchObject({ unit: "W", decimals: 2 });
    }
    const adcs = power.find((parameter) => parameter.name === "ADCS_P");
    expect(adcs?.label).toBe("ADCS load");
    expect(formatValue({ value: 0.689 }, 2, "W", "ADCS_P")).toBe("0.69 W");
  });

  it("asks Yamcs for the four loads", () => {
    const asked = (JSON.parse(BATCH_GET_BODY) as { id: { name: string }[] }).id.map(
      (id) => id.name,
    );

    expect(asked).toEqual(
      expect.arrayContaining([
        "/BALKAN2/OBC_P",
        "/BALKAN2/ADCS_P",
        "/BALKAN2/UHF_P",
        "/BALKAN2/HEATER_P",
      ]),
    );
  });
});

describe("the Thermal group", () => {
  it("lists the four temperatures in °C to 1 decimal, then the heater", () => {
    const thermal = PARAMETERS.filter((parameter) => parameter.group === "Thermal");

    expect(thermal.map((parameter) => parameter.name)).toEqual([
      "BAT_T",
      "OBC_T",
      "SA_T",
      "STRUCT_T",
      "HEATER_STATE",
    ]);
    for (const temperature of thermal.slice(0, 4)) {
      expect(temperature).toMatchObject({ unit: "°C", decimals: 1 });
    }
    expect(formatValue({ value: -53.21 }, 1, "°C", "SA_T")).toBe("-53.2 °C");
  });

  it("asks Yamcs for the heater's setting beside its state", () => {
    const asked = (JSON.parse(BATCH_GET_BODY) as { id: { name: string }[] }).id.map(
      (id) => id.name,
    );

    expect(asked).toEqual(
      expect.arrayContaining(["/BALKAN2/HEATER_STATE", "/BALKAN2/HEATER_MODE"]),
    );
  });

  it("reads the heater as On or Off with its setting, AUTO blue and OFF amber", () => {
    const at = { generationMs: 0, limit: "none" as const, warning: null, alarm: null };
    const snapshot = (state: string, mode?: string): TelemetrySnapshot => ({
      HEATER_STATE: { ...at, value: state },
      ...(mode ? { HEATER_MODE: { ...at, value: mode } } : {}),
    });

    expect(heaterView(snapshot("ON", "AUTO"))).toEqual({ state: "On", mode: "AUTO" });
    expect(heaterView(snapshot("OFF", "OFF"))).toEqual({ state: "Off", mode: "OFF" });
    expect(heaterView(snapshot("OFF", "NONE"))).toEqual({ state: "Off", mode: null });
    expect(heaterView(snapshot("OFF"))).toEqual({ state: "Off", mode: null });
    expect(heaterView({})).toBeNull();
    expect([heaterModeTone("AUTO"), heaterModeTone("OFF")]).toEqual(["info", "warning"]);
  });
});

describe("the ADCS group", () => {
  it("lists the attitude between Platform and Link, mode first", () => {
    const groups = [...new Set(PARAMETERS.map((parameter) => parameter.group))];
    const adcs = PARAMETERS.filter((parameter) => parameter.group === "ADCS");

    expect(groups).toEqual(["Power", "Platform", "ADCS", "Thermal", "Payload", "Link"]);
    expect(adcs.map((parameter) => parameter.name)).toEqual([
      "ADCS_MODE",
      "POINT_ERR",
      "SUN_ANGLE",
      "RATE_X",
      "RATE_Y",
      "RATE_Z",
      "RW_X",
      "RW_Y",
      "RW_Z",
      "ATT_QW",
      "ATT_QX",
      "ATT_QY",
      "ATT_QZ",
    ]);
  });

  it("gives angles in degrees, rates in °/s, wheels in rpm and the quaternion bare", () => {
    expect(formatValue({ value: 0.37 }, 2, "°", "POINT_ERR")).toBe("0.37°");
    expect(formatValue({ value: -0.051 }, 2, "°/s", "RATE_Y")).toBe("-0.05 °/s");
    expect(formatValue({ value: 4801 }, 0, "rpm", "RW_Z")).toBe("4801 rpm");
    expect(formatValue({ value: -0.79998 }, 4, "", "ATT_QY")).toBe("-0.8000");
  });

  it("shows DETUMBLE amber and SUN and NADIR blue", () => {
    expect(adcsModeTone("DETUMBLE")).toBe("warning");
    expect(adcsModeTone("SUN")).toBe("info");
    expect(adcsModeTone("NADIR")).toBe("info");
  });
});
