import { describe, expect, it } from "vitest";

import type { LoggedPass } from "../stations/passLogApi";
import type { Contact, StationLink } from "../telemetry/contactApi";
import type { LimitState, TelemetrySnapshot } from "../telemetry/yamcsApi";
import {
  bodyRate,
  fastestWheelRpm,
  parseSparkSamples,
  sparklinePaths,
  subsystemCards,
  worstLimit,
} from "./subsystemsView";

const AT = Date.parse("2026-10-30T09:14:07Z");

function value(v: number | string, limit: LimitState = "ok") {
  return { value: v, generationMs: AT, limit, warning: null, alarm: null };
}

const SNAPSHOT: TelemetrySnapshot = {
  BAT_SOC: value(87.25),
  BAT_V: value(15.912),
  BAT_I: value(-0.974),
  SA_P: value(38.4),
  SA_I: value(2.3),
  BUS_P: value(15.5),
  OBC_MODE: value("NOMINAL", "none"),
  OBC_UPTIME: value(15_495_385, "none"),
  HK_INTERVAL: value(1, "none"),
  STORE_COUNT: value(6250, "none"),
  TX_STATE: value("ON", "none"),
  TX_POWER: value(30),
  HK_COUNT: value(1_234_567, "none"),
  ADCS_MODE: value("SUN", "none"),
  POINT_ERR: value(0.04),
  SUN_ANGLE: value(0.04, "none"),
  RATE_X: value(0.03, "none"),
  RATE_Y: value(-0.04, "none"),
  RATE_Z: value(0, "none"),
  RW_X: value(1234),
  RW_Y: value(-4901, "warn"),
  RW_Z: value(89),
  BAT_T: value(9.0),
  OBC_T: value(-2.5),
  SA_T: value(42.41),
  STRUCT_T: value(5.08),
  HEATER_STATE: value("ON", "none"),
  HEATER_MODE: value("AUTO", "none"),
};

const PLANA: StationLink = {
  station_id: "plana",
  station_name: "Plana",
  elevation_deg: 30,
  azimuth_deg: 120,
  range_km: 900,
  range_rate_km_s: -3,
  doppler_shift_hz: 4000,
  path_loss_db: 144,
  eb_n0_db: 20,
  link_margin_db: 12.34,
  frames_received: 60,
  frames_lost: 0,
  uplink: null,
};
const IN_CONTACT: Contact = {
  kind: "contact",
  utc: "2026-10-30T09:14:08Z",
  links: [PLANA],
  prime: "plana",
  uplink_station: null,
  command_frames_dropped: 0,
  last_passes: [],
  last_frame: { utc: "2026-10-30T09:14:07Z", station_id: "plana", station_name: "Plana" },
  stations: [],
};
const BETWEEN_PASSES: Contact = { ...IN_CONTACT, links: [], prime: null };

function card(id: string, snapshot = SNAPSHOT, contact: Contact | null = IN_CONTACT) {
  const found = subsystemCards(snapshot, { offsetS: 1.3, measuredAtMs: AT }, contact, null).find(
    (c) => c.id === id,
  );
  if (!found) throw new Error(`no ${id} card`);
  return found;
}

describe("the subsystem cards", () => {
  it("come in the grid's order", () => {
    expect(subsystemCards(SNAPSHOT, null, null, null).map((c) => c.id)).toEqual([
      "EPS",
      "ADCS",
      "OBC",
      "COMMS",
      "TCS",
      "PAYLOAD",
    ]);
  });

  it("give EPS its four values and the State of charge as its bar", () => {
    const eps = card("EPS");

    expect(eps.rows).toEqual([
      { label: "State of charge", value: "87.3 %" },
      { label: "Battery voltage", value: "15.91 V" },
      { label: "Solar input", value: "38.4 W" },
      { label: "Bus load", value: "15.5 W" },
    ]);
    expect(eps.progress.fraction).toBeCloseTo(0.8725);
    expect(eps.chip).toBe("NOMINAL");
  });

  it("give EPS the worst limit state of its values and the loads by subsystem", () => {
    expect(card("EPS", { ...SNAPSHOT, ADCS_P: value(2.1, "warn") }).chip).toBe("WARN");
    expect(card("EPS", { ...SNAPSHOT, UHF_P: value(6.7, "alarm") }).chip).toBe("ALARM");
    expect(card("EPS", { ...SNAPSHOT, OBC_P: value(0.4), HEATER_P: value(0) }).chip).toBe(
      "NOMINAL",
    );
  });

  it("give ADCS its mode, pointing error, fastest wheel and body rate", () => {
    const adcs = card("ADCS");

    expect(adcs.rows).toEqual([
      { label: "Mode", value: "SUN" },
      { label: "Pointing error", value: "0.04°" },
      { label: "Fastest wheel", value: "4901 rpm" },
      { label: "Body rate", value: "0.05 °/s" },
    ]);
    // The fastest wheel's share of its momentum: speed over its 6,000 rpm top.
    expect(adcs.progress.fraction).toBeCloseTo(4901 / 6000);
    expect(adcs.chip).toBe("WARN");
  });

  it("give OBC its Mode, uptime, offset and store fill", () => {
    const obc = card("OBC");

    expect(obc.rows).toEqual([
      { label: "Mode", value: "NOMINAL" },
      { label: "Uptime", value: "179 d 08 h 16 min" },
      { label: "Onboard time offset", value: "+1.3 s" },
      { label: "Onboard store", value: "62% · 4.3 days" },
    ]);
    expect(obc.progress.fraction).toBeCloseTo(6250 / 10_080);
  });

  it("give COMMS the Link margin during a pass, and none between passes", () => {
    expect(card("COMMS").rows).toEqual([
      { label: "Transmitter", value: "ON" },
      { label: "S-band transmitter", value: null },
      { label: "Transmit power", value: "30.0 dBm" },
      { label: "Packets sent", value: "1,234,567" },
      { label: "Link margin", value: "12.3 dB" },
    ]);
    expect(card("COMMS").progress.fraction).toBeCloseTo(12.34 / 20);

    const between = card("COMMS", SNAPSHOT, BETWEEN_PASSES);
    expect(between.rows[4]).toEqual({ label: "Link margin", value: "Between passes" });
    expect(between.progress.fraction).toBeNull();
  });

  it("give COMMS the last logged Pass's best margin between passes, and the live one in a pass", () => {
    const logged: LoggedPass = {
      station_id: "svalbard",
      station_name: "Svalbard",
      aos: "2026-10-30T08:01:00Z",
      los: "2026-10-30T08:12:30Z",
      frames_received: 640,
      frames_lost: 3,
      command_frames_sent: 0,
      best_link_margin_db: 17.06,
      best_uplink_margin_db: 31.2,
      cut: false,
    };
    const comms = (contact: Contact) =>
      subsystemCards(SNAPSHOT, null, contact, logged).find((c) => c.id === "COMMS");

    expect(comms(BETWEEN_PASSES)?.rows[4]).toEqual({
      label: "Last Pass margin",
      value: "17.1 dB · Svalbard",
    });
    expect(comms(BETWEEN_PASSES)?.progress.fraction).toBeCloseTo(17.06 / 20);
    expect(comms(IN_CONTACT)?.rows[4]).toEqual({ label: "Link margin", value: "12.3 dB" });
  });

  it("give TCS three temperatures and the heater, the battery's range as its bar", () => {
    const tcs = card("TCS");

    expect(tcs.what).toBe("Thermal Control");
    expect(tcs.rows).toEqual([
      { label: "Battery", value: "9.0 °C" },
      { label: "Onboard computer", value: "-2.5 °C" },
      { label: "Solar array", value: "42.4 °C" },
      { label: "Heater", value: "On · AUTO" },
    ]);
    // The battery's place in its 0 to 45 °C WARN range.
    expect(tcs.progress.fraction).toBeCloseTo(9 / 45);
    expect(tcs.chip).toBe("NOMINAL");
    expect(tcs.sparkline).toBe("BAT_T");
  });

  it("give TCS the worst limit state of the four temperatures", () => {
    expect(card("TCS", { ...SNAPSHOT, BAT_T: value(-3.8, "warn") }).chip).toBe("WARN");
    expect(card("TCS", { ...SNAPSHOT, STRUCT_T: value(-45, "warn") }).chip).toBe("WARN");
    expect(card("TCS", { ...SNAPSHOT, SA_T: value(-105, "alarm") }).chip).toBe("ALARM");
    expect(card("TCS", { ...SNAPSHOT, BAT_T: value(-3.8, "warn") }).progress.fraction).toBe(0);
  });

  it("say No data, with no chip and no bar, before any Telemetry", () => {
    const eps = card("EPS", {});

    expect(eps.rows.every((row) => row.value === null)).toBe(true);
    expect(eps.chip).toBeNull();
    expect(eps.progress).toEqual({ label: "State of charge", value: null, fraction: null });
  });

  it("give PAYLOAD the imager, the Payload Store's fill as its bar, and the last capture", () => {
    const payload = subsystemCards(
      {
        ...SNAPSHOT,
        IMAGER_STATE: value("IDLE", "none"),
        PAYLOAD_USED_MB: value(3_225),
        PAYLOAD_FILL_PCT: value(85.5, "warn"),
        PAYLOAD_FILES: value(40),
        IMAGE_NUMBER: { ...value(40, "none"), generationMs: Date.parse("2026-10-31T14:02:07Z") },
      },
      null,
      null,
      null,
    ).find((c) => c.id === "PAYLOAD");

    expect(payload?.rows).toEqual([
      { label: "Imager", value: "IDLE" },
      { label: "Payload Store", value: "3.2 GB of 128 GB" },
      { label: "Images onboard", value: "40" },
      { label: "Last capture", value: "31 Oct 14:02:07 UTC" },
    ]);
    expect(payload?.chip).toBe("WARN");
    expect(payload?.progress.fraction).toBeCloseTo(0.855);
  });

  it("name what each bar measures, with its reading", () => {
    const bars = subsystemCards(SNAPSHOT, null, IN_CONTACT, null)
      .filter((each) => each.id !== "PAYLOAD")
      .map((each) => `${each.progress.label}: ${each.progress.value}`);

    expect(bars).toEqual([
      "State of charge: 87%",
      "Fastest wheel: 4901 of 6000 rpm",
      "Onboard store: 62%",
      "Link margin: 12 of 20 dB",
      "Battery temperature: 9 of 45 °C",
    ]);
  });

  it("open S3 plotting the main parameter, S4 for the radio, or S15 for the imager", () => {
    expect(subsystemCards(SNAPSHOT, null, null, null).map((c) => c.target)).toEqual([
      { screen: "telemetry", plot: "BAT_SOC" },
      { screen: "telemetry", plot: "POINT_ERR" },
      { screen: "telemetry", plot: "STORE_COUNT" },
      { screen: "ground-stations" },
      { screen: "telemetry", plot: "BAT_T" },
      { screen: "payload" },
    ]);
  });
});

describe("the worst limit state", () => {
  it("is ALARM over WARN over NOMINAL, ignoring values without limits", () => {
    expect(worstLimit([value(1, "ok"), value(2, "none")])).toBe("NOMINAL");
    expect(worstLimit([value(1, "ok"), value(2, "warn")])).toBe("WARN");
    expect(worstLimit([value(1, "warn"), value(2, "alarm"), undefined])).toBe("ALARM");
    expect(worstLimit([undefined])).toBeNull();
  });
});

describe("the attitude's summaries", () => {
  it("take the fastest wheel either way round, and the body rate's length", () => {
    expect(fastestWheelRpm(SNAPSHOT)).toBe(4901);
    expect(bodyRate(SNAPSHOT)).toBeCloseTo(0.05);
    expect(fastestWheelRpm({})).toBeNull();
    expect(bodyRate({ RATE_X: value(1) })).toBeNull();
  });
});

describe("the sparkline", () => {
  const window = { startMs: 0, endMs: 1000, bucketMs: 100, width: 100, height: 46 };

  it("spans the window and its own range, breaking at a gap", () => {
    const paths = sparklinePaths(
      [
        { timeMs: 0, value: 10 },
        { timeMs: 100, value: 20 },
        { timeMs: 800, value: 15 },
        { timeMs: 900, value: 10 },
      ],
      window,
    );

    expect(paths.line).toBe("M0.0,44.0L10.0,2.0M80.0,23.0L90.0,44.0");
    expect(paths.area).toBe(
      "M0.0,46L0.0,44.0L10.0,2.0L10.0,46ZM80.0,46L80.0,23.0L90.0,44.0L90.0,46Z",
    );
  });

  it("draws a flat series across the middle, and nothing without samples", () => {
    expect(sparklinePaths([{ timeMs: 500, value: 3 }], window).line).toBe("M50.0,23.0");
    expect(sparklinePaths([], window)).toEqual({ line: "", area: "" });
  });

  it("reads Yamcs's downsampled buckets", () => {
    expect(
      parseSparkSamples({ sample: [{ time: "2026-10-30T07:57:20Z", avg: 100, n: 116 }] }),
    ).toEqual([{ timeMs: Date.parse("2026-10-30T07:57:20Z"), value: 100 }]);
    expect(parseSparkSamples({ sample: [{ time: "2026-10-30T08:18:08Z", n: 0 }] })).toEqual([]);
    expect(parseSparkSamples({})).toEqual([]);
    expect(() => parseSparkSamples({ sample: [{ time: "x" }] })).toThrow();
  });
});
