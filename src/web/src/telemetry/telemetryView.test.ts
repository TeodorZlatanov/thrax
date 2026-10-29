import { describe, expect, it } from "vitest";

import type { PassSummary } from "../passes/passesApi";
import type { Contact } from "./contactApi";
import { parseContact } from "./contactApi";
import {
  formatUptime,
  formatValue,
  gaugeFill,
  LATE_AFTER_MS,
  type TelemetryInputs,
  telemetryView,
} from "./telemetryView";
import type { TelemetrySnapshot } from "./yamcsApi";

const PACKET_MS = Date.parse("2026-10-29T14:32:07Z");
const SNAPSHOT: TelemetrySnapshot = {
  BAT_SOC: { value: 87.25, generationMs: PACKET_MS, limit: "ok", warning: null, alarm: null },
};
const PLANA = { id: "plana", name: "Plana", elevation_deg: 23.1 };
const IN_CONTACT: Contact = {
  kind: "contact",
  utc: "2026-10-29T14:32:08Z",
  in_view: [PLANA],
  via: "plana",
  last_frame: { utc: "2026-10-29T14:32:07Z", station_id: "plana", station_name: "Plana" },
};
const OUT_OF_CONTACT: Contact = { ...IN_CONTACT, in_view: [], via: null };
const NEXT_PASS = {
  id: "plana-1",
  station_id: "plana",
  aos: "2026-10-29T15:55:52Z",
  los: "2026-10-29T16:05:00Z",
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

  it("is receiving during a pass, through the highest station", () => {
    const view = telemetryView(inputs({}));

    expect(view).toMatchObject({ kind: "values", receiving: true, late: false, paused: false });
    expect(view.kind === "values" && view.headline).toBe(
      "Real-time · 1 packet/s · receiving via PLANA",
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

  it("leaves out the station when the emulator isn't answering", () => {
    const view = telemetryView(inputs({ contactLost: true, nowMs: PACKET_MS + 60_000 }));

    expect(view.kind === "values" && view.headline).toBe(
      "Last frame 14:32:07 UTC · next AOS PLANA in 1:22:45",
    );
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
  });
});
