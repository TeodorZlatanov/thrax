import { describe, expect, it } from "vitest";

import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassList, PassSummary } from "../passes/passesApi";
import type { Contact } from "../telemetry/contactApi";
import type { HistoryEntry } from "./commandingApi";
import {
  type CommandingContactInputs,
  commandingContactView,
  formatRunTime,
  historyRow,
  historyRows,
  LOST_TO_RESTART_AFTER_MS,
  queueRows,
  runLine,
  stageTone,
  queuedBy,
} from "./commandingView";

const NOW_MS = Date.parse("2026-10-29T13:08:15Z");
const PROVENANCE = { name: "test", url: null };

function station(id: string, name: string, canTransmit: boolean): GroundStation {
  return {
    id,
    name,
    location: { latitude_deg: 42, longitude_deg: 23, approximate: false, source: PROVENANCE },
    altitude: { metres: 1100, approximate: false, source: PROVENANCE },
    elevation_mask: { degrees: 5, source: PROVENANCE },
    bands: { names: ["UHF"], source: PROVENANCE },
    uhf_transmit: canTransmit
      ? {
          transmit_power: { watts: 50, source: PROVENANCE },
          antenna_gain: { dbic: 15.5, source: PROVENANCE },
        }
      : null,
    maintenance_windows: [],
  };
}

const STATIONS = [
  station("plana", "Plana", true),
  station("satnogs-4111", "SatNOGS Plyachka", false),
];

function pass(stationId: string, aos: string, los: string): PassSummary {
  return {
    id: `${stationId}-${aos}`,
    station_id: stationId,
    aos,
    los,
    maintenance: null,
  } as PassSummary;
}

function passes(...list: PassSummary[]): PassList {
  return { kind: "passes", passes: list } as unknown as PassList;
}

const CONTACT: Contact = {
  kind: "contact",
  utc: "2026-10-29T13:08:15Z",
  links: [],
  prime: null,
  uplink_station: null,
  command_frames_dropped: 0,
  last_passes: [],
  last_frame: null,
  stations: [],
};

function view(overrides: Partial<CommandingContactInputs> = {}) {
  return commandingContactView({
    contact: CONTACT,
    contactLost: false,
    yamcsLost: false,
    passes: passes(),
    stations: STATIONS,
    nowMs: NOW_MS,
    ...overrides,
  });
}

describe("the Commanding contact line", () => {
  it("names the uplink station and its LOS during contact, and lets Send through", () => {
    const inPass = pass("plana", "2026-10-29T13:05:00Z", "2026-10-29T13:15:57Z");
    expect(
      view({ contact: { ...CONTACT, uplink_station: "plana" }, passes: passes(inPass) }),
    ).toEqual({
      line: "Uplink via PLANA · LOS in 7:42",
      warning: false,
      sendBlocked: null,
      target: "PLANA, in contact",
      nextUplink: null,
    });
  });

  it("gives the next AOS at a station that can transmit, skipping Plyachka's passes", () => {
    const plyachka = pass("satnogs-4111", "2026-10-29T13:30:00Z", "2026-10-29T13:40:00Z");
    const plana = pass("plana", "2026-10-29T14:32:00Z", "2026-10-29T14:40:00Z");
    expect(view({ passes: passes(plyachka, plana) })).toEqual({
      line: "No uplink station in contact · next AOS PLANA in 1:23:45",
      warning: false,
      sendBlocked: "No uplink station in contact. Next AOS: PLANA 14:32 UTC (in 1:23:45).",
      target: "PLANA 14:32 UTC",
      nextUplink: "PLANA in 1:23:45",
    });
  });

  it("says when no uplink pass is left in the next 24 hours", () => {
    const plyachka = pass("satnogs-4111", "2026-10-29T13:30:00Z", "2026-10-29T13:40:00Z");
    expect(view({ passes: passes(plyachka) })).toMatchObject({
      line: "No uplink pass in the next 24 hours",
      sendBlocked: "No uplink station in contact. No uplink pass in the next 24 hours.",
    });
  });

  it("blocks Send while the emulator is lost, because Commands would be dropped", () => {
    expect(view({ contactLost: true })).toEqual({
      line: "Uplink unknown: the Ground Station Emulator isn't responding. Retrying.",
      warning: true,
      sendBlocked: "Uplink unknown: the Ground Station Emulator isn't responding. Retrying.",
      target: null,
      nextUplink: null,
    });
  });

  it("blocks Send while Yamcs is lost, even in contact", () => {
    expect(
      view({ contact: { ...CONTACT, uplink_station: "plana" }, yamcsLost: true }),
    ).toMatchObject({
      line: "Uplink via PLANA",
      sendBlocked: "Commanding paused: Yamcs isn't responding. Retrying.",
    });
  });

  it("blocks Send until the emulator's first answer", () => {
    expect(view({ contact: null })).toMatchObject({ sendBlocked: "Checking the uplink." });
  });
});

const SENT_MS = Date.parse("2026-10-29T13:07:19.655Z");

function entry(attributes: Record<string, string | number>): HistoryEntry {
  return {
    id: "1793283176651-172.26.0.8-0",
    name: "PING",
    generationMs: SENT_MS - 4,
    origin: "172.26.0.8",
    arguments: [],
    attributes: {
      Acknowledge_Queued_Status: "OK",
      Acknowledge_Queued_Time: SENT_MS - 4,
      "ccsds-seqcount": 7,
      ...attributes,
    },
  };
}

const SENT = { Acknowledge_Sent_Status: "OK", Acknowledge_Sent_Time: SENT_MS };

describe("a command history row", () => {
  it("moves through QUEUED, SENT, ACCEPTED and COMPLETED as Yamcs records each stage", () => {
    const stages = [
      {},
      SENT,
      { ...SENT, Verifier_Acceptance_Status: "OK" },
      { ...SENT, Verifier_Acceptance_Status: "OK", Verifier_Completion_Status: "OK" },
    ].map((attributes) => historyRow(entry(attributes)).stage);
    expect(stages).toEqual(["QUEUED", "SENT", "ACCEPTED", "COMPLETED"]);
  });

  it("shows the time it was sent, the Command, the sequence count and each step", () => {
    const row = historyRow(
      entry({
        ...SENT,
        Verifier_Acceptance_Status: "OK",
        Verifier_Acceptance_Time: SENT_MS + 352,
      }),
    );
    expect(row).toMatchObject({
      command: "PING",
      arguments: "",
      sentAt: "13:07:19",
      message: "Accepted",
      sequenceCount: 7,
    });
    expect(row.steps).toEqual([
      { name: "Queued", status: "OK", time: "13:07:19" },
      { name: "Sent", status: "OK", time: "13:07:19" },
      { name: "Acceptance", status: "OK", time: "13:07:20" },
    ]);
  });

  it("says which report never came when it times out", () => {
    expect(historyRow(entry({ ...SENT, Verifier_Acceptance_Status: "TIMEOUT" }))).toMatchObject({
      stage: "TIMED OUT",
      message: "No acceptance report within 10 s",
    });
    expect(
      historyRow(
        entry({
          ...SENT,
          Verifier_Acceptance_Status: "OK",
          Verifier_Completion_Status: "TIMEOUT",
        }),
      ),
    ).toMatchObject({ stage: "TIMED OUT", message: "No completion report within 30 s" });
  });

  it("gives the failure report's reason, and Yamcs's when it couldn't send", () => {
    expect(
      historyRow(
        entry({
          ...SENT,
          Verifier_Acceptance_Status: "NOK",
          Verifier_Acceptance_Message: "unknown Command",
        }),
      ),
    ).toMatchObject({ stage: "FAILED", message: "Failed at acceptance: unknown Command" });
    expect(
      historyRow(
        entry({ Acknowledge_Sent_Status: "NOK", Acknowledge_Sent_Message: "no link available" }),
      ),
    ).toMatchObject({ stage: "FAILED", message: "Not sent: no link available" });
  });

  it("marks a Command an Automatic Pass sent, and no other", () => {
    expect(historyRow({ ...entry(SENT), origin: "automatic-pass" }).automatic).toBe(true);
    expect(historyRow({ ...entry(SENT), origin: "172.26.0.16" }).automatic).toBe(false);
  });

  it("names the Operator's arguments", () => {
    const withArguments = {
      ...entry(SENT),
      arguments: [{ name: "mode", value: "SAFE" }],
    };
    expect(historyRow(withArguments).arguments).toEqual("mode=SAFE");
  });

  it("lists the last 24 hours, newest first", () => {
    const older = { ...entry(SENT), id: "older" };
    const newer = {
      ...entry({ ...SENT, Acknowledge_Sent_Time: SENT_MS + 60_000 }),
      id: "newer",
      generationMs: SENT_MS + 60_000,
    };
    const stale = { ...entry({}), id: "stale", generationMs: NOW_MS - 25 * 60 * 60 * 1000 };
    expect(historyRows([older, stale, newer], NOW_MS).map((row) => row.id)).toEqual([
      "newer",
      "older",
    ]);
  });

  it("says when a time-tagged Command will run once it is stored", () => {
    const runAt = Date.parse("2026-10-29T18:00:00Z");
    const stored = entry({
      ...SENT,
      pus11ScheduleAt: runAt,
      Verifier_Acceptance_Status: "OK",
      Verifier_Completion_Status: "OK",
    });

    expect(historyRow(stored, null, NOW_MS)).toMatchObject({
      stage: "COMPLETED",
      message: "Stored for 18:00:00.0 onboard",
      runAtMs: runAt,
    });
    expect(formatRunTime(runAt + 24 * 60 * 60 * 1000, NOW_MS)).toBe("2026-10-30 18:00:00 UTC");
    expect(historyRow(entry(SENT)).runAtMs).toBeNull();
  });

  it("colours a chip by its stage", () => {
    expect(["QUEUED", "SENT", "ACCEPTED"].map((stage) => stageTone(stage as "SENT"))).toEqual([
      "info",
      "info",
      "info",
    ]);
    expect(stageTone("COMPLETED")).toBe("nominal");
    expect(stageTone("FAILED")).toBe("alarm");
    expect(stageTone("TIMED OUT")).toBe("warning");
  });
});

describe("the next-pass queue in the history", () => {
  const QUEUED_ONLY = entry({});

  it("shows a held Command as QUEUED", () => {
    const held = new Set([QUEUED_ONLY.id]);

    expect(historyRow(QUEUED_ONLY, held, SENT_MS + 60_000)).toMatchObject({
      stage: "QUEUED",
      message: "Waiting in the queue",
    });
  });

  it("shows a removed Command as REMOVED", () => {
    const removed = entry({
      Acknowledge_Released_Status: "NOK",
      Acknowledge_Released_Message: "Rejected by guest",
    });

    expect(historyRow(removed, new Set(), SENT_MS)).toMatchObject({
      stage: "REMOVED",
      message: "Removed from the queue",
    });
    expect(stageTone("REMOVED")).toBe("neutral");
  });

  it("shows a Command lost to a Yamcs restart as REMOVED, once it has had time to be released", () => {
    const soon = QUEUED_ONLY.generationMs + LOST_TO_RESTART_AFTER_MS - 1;
    const later = QUEUED_ONLY.generationMs + LOST_TO_RESTART_AFTER_MS + 1;

    expect(historyRow(QUEUED_ONLY, new Set(), soon).stage).toBe("QUEUED");
    expect(historyRow(QUEUED_ONLY, new Set(), later)).toMatchObject({
      stage: "REMOVED",
      message: "Yamcs restarted",
    });
    // Before the queue has answered, nothing is called lost.
    expect(historyRow(QUEUED_ONLY, null, later).stage).toBe("QUEUED");
  });

  it("numbers the held Commands in the order they go up", () => {
    const rows = queueRows([
      { id: "a", name: "PING", generationMs: SENT_MS, values: {} },
      { id: "b", name: "SET_MODE", generationMs: SENT_MS + 2000, values: { mode: "NOMINAL" } },
    ]);

    expect(rows).toEqual([
      { id: "a", number: "001", command: "PING", arguments: "", queuedAt: "13:07:19" },
      {
        id: "b",
        number: "002",
        command: "SET_MODE",
        arguments: "mode=NOMINAL",
        queuedAt: "13:07:21",
      },
    ]);
  });
});

describe("a time-tagged Command's later run", () => {
  const RUN_AT = Date.parse("2026-10-29T18:00:00Z");
  const report = (subtype: number, reason: number | null = null, late = 0) => ({
    subtype,
    apid: 100,
    sequenceCount: 12,
    reason,
    generationMs: RUN_AT + late,
  });

  it("says when it ran and that it completed", () => {
    expect(runLine(RUN_AT, 12, [report(1, null, 3000), report(7, null, 3000)])).toBe(
      "Ran 18:00:03.0 onboard · COMPLETED",
    );
  });

  it("gives the reason a run failed", () => {
    expect(runLine(RUN_AT, 12, [report(2, 3)])).toBe(
      "Ran 18:00:00.0 onboard · FAILED: not allowed in safe mode",
    );
  });

  it("says why an entry was skipped", () => {
    expect(runLine(RUN_AT, 12, [report(4, 4)])).toBe("Skipped 18:00:00.0 onboard · safe mode");
    expect(runLine(RUN_AT, 12, [report(4, 5)])).toBe(
      "Skipped 18:00:00.0 onboard · schedule disabled",
    );
  });

  it("ignores reports about another Command or from another time", () => {
    expect(runLine(RUN_AT, 13, [report(7)])).toBeNull();
    expect(runLine(RUN_AT, 12, [report(7, null, -60_000), report(7, null, 60_000)])).toBeNull();
  });

  it("shows the run in the history row's message once its reports are down", () => {
    const stored = entry({
      ...SENT,
      "ccsds-seqcount": 12,
      pus11ScheduleAt: RUN_AT,
      Verifier_Acceptance_Status: "OK",
      Verifier_Completion_Status: "OK",
    });

    const row = historyRow(stored, null, NOW_MS, [report(1), report(7)]);
    expect(row).toMatchObject({ stage: "COMPLETED", run: "Ran 18:00:00.0 onboard · COMPLETED" });
    expect(row.message).toBe("Ran 18:00:00.0 onboard · COMPLETED");
  });
});

it("knows who queued a Command from its origin, and nobody from any other", () => {
  const account = "7f0c2f8e-3a55-4b3e-9d1a-0d2c5c3a9b11";

  expect(queuedBy(`operator-${account}`)).toEqual({ role: "operator", account });
  expect(queuedBy("automatic-pass")).toBeNull();
  expect(queuedBy("172.26.0.5")).toBeNull();
});
