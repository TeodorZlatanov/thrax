import { describe, expect, it } from "vitest";

import type { HistoryEntry } from "../commanding/commandingApi";
import type { CommandingContactView } from "../commanding/commandingView";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassList } from "../passes/passesApi";
import type { ScheduleReport } from "./scheduleApi";
import {
  marginProblem,
  reportLine,
  runTimeProblem,
  scheduleNotice,
  scheduleRows,
  scheduleStateView,
  stationAt,
  transmitWindow,
  windowPasses,
} from "./scheduleView";

const NOW_MS = Date.parse("2026-10-29T14:40:00Z");
const PING_AT = Date.parse("2026-10-29T18:00:00Z");
const TX_OFF_AT = Date.parse("2026-10-29T18:10:00.500Z");

function timeTagged(
  id: string,
  name: string,
  sequenceCount: number,
  runAtMs: number,
  sentMs: number,
  extra: Record<string, string | number> = {},
): HistoryEntry {
  return {
    id,
    name,
    generationMs: sentMs - 5,
    origin: "172.26.0.8",
    arguments: name === "SET_MODE" ? [{ name: "mode", value: "SAFE" }] : [],
    attributes: {
      Acknowledge_Queued_Status: "OK",
      Acknowledge_Released_Status: "OK",
      Acknowledge_Sent_Status: "OK",
      Acknowledge_Sent_Time: sentMs,
      "ccsds-seqcount": sequenceCount,
      pus11ScheduleAt: runAtMs,
      ...extra,
    },
  };
}

const REPORT: ScheduleReport = {
  generationMs: Date.parse("2026-10-29T14:32:07Z"),
  entries: [
    { runAtMs: PING_AT, apid: 100, sequenceCount: 12 },
    { runAtMs: TX_OFF_AT, apid: 100, sequenceCount: 14 },
  ],
};

const PING = timeTagged("ping", "PING", 12, PING_AT, Date.parse("2026-10-29T14:30:00Z"));
const TX_OFF = timeTagged("tx-off", "TX_OFF", 14, TX_OFF_AT, Date.parse("2026-10-29T14:31:00Z"));

describe("the Onboard Schedule's entries", () => {
  it("lists the reported entries soonest first, named from the command history", () => {
    expect(scheduleRows(REPORT, [TX_OFF, PING], NOW_MS, null)).toMatchObject([
      { command: "PING", runAt: "18:00:00 UTC", unconfirmed: false, sequenceCount: 12 },
      { command: "TX_OFF", runAt: "18:10:00 UTC", unconfirmed: false, sequenceCount: 14 },
    ]);
  });

  it("names an entry the history doesn't know by its APID and sequence count", () => {
    expect(scheduleRows(REPORT, [], NOW_MS, null).map((row) => row.command)).toEqual([
      "Command 100/12",
      "Command 100/14",
    ]);
  });

  it("adds what was sent since the report, marked, until a report includes it", () => {
    const later = timeTagged(
      "mode",
      "SET_MODE",
      20,
      Date.parse("2026-10-29T17:00:00Z"),
      Date.parse("2026-10-29T14:35:00Z"),
    );

    const rows = scheduleRows(REPORT, [PING, TX_OFF, later], NOW_MS, null);
    expect(rows[0]).toMatchObject({
      command: "SET_MODE",
      arguments: "mode=SAFE",
      unconfirmed: true,
    });
    const included = {
      ...REPORT,
      generationMs: NOW_MS - 1000,
      entries: [
        ...REPORT.entries,
        {
          runAtMs: Date.parse("2026-10-29T17:00:00Z"),
          apid: 100,
          sequenceCount: 20,
        },
      ],
    };
    expect(scheduleRows(included, [PING, TX_OFF, later], NOW_MS, null)[0].unconfirmed).toBe(false);
  });

  it("leaves out an insert still queued, refused or removed", () => {
    const sentAt = Date.parse("2026-10-29T14:35:00Z");
    const queued = {
      ...timeTagged("q", "PING", 21, PING_AT + 1000, sentAt),
      attributes: {
        Acknowledge_Queued_Status: "OK",
        "ccsds-seqcount": 21,
        pus11ScheduleAt: PING_AT + 1000,
      },
    };
    const refused = timeTagged("r", "PING", 22, PING_AT + 2000, sentAt, {
      Verifier_Acceptance_Status: "NOK",
    });

    expect(scheduleRows(null, [queued, refused], NOW_MS, null)).toEqual([]);
  });

  it("drops an entry once its delete Command has completed", () => {
    const deleting = {
      id: "delete",
      name: "SCHEDULE_DELETE",
      generationMs: NOW_MS - 1000,
      origin: "172.26.0.8",
      arguments: [
        { name: "entry_apid", value: "100" },
        { name: "entry_sequence_count", value: "12" },
      ],
      attributes: {
        Acknowledge_Sent_Status: "OK",
        Verifier_Acceptance_Status: "OK",
      } as Record<string, string | number>,
    };

    expect(scheduleRows(REPORT, [PING, TX_OFF, deleting], NOW_MS, null)).toHaveLength(2);
    deleting.attributes.Verifier_Completion_Status = "OK";
    expect(
      scheduleRows(REPORT, [PING, TX_OFF, deleting], NOW_MS, null).map((row) => row.command),
    ).toEqual(["TX_OFF"]);

    // Sequence counts come round again, so a delete from days ago was of another entry.
    const daysAgo = { ...deleting, generationMs: NOW_MS - 3 * 24 * 60 * 60 * 1000 };
    expect(scheduleRows(REPORT, [PING, TX_OFF, daysAgo], NOW_MS, null)).toHaveLength(2);
  });

  it("shows each entry's UTC from its onboard time and the offset, with the onboard time beside it", () => {
    const offset = { offsetS: 1.3, measuredAtMs: NOW_MS };

    expect(scheduleRows(REPORT, [PING, TX_OFF], NOW_MS, offset)[0]).toMatchObject({
      command: "PING",
      runAtMs: PING_AT - 1300,
      runAt: "17:59:58 UTC",
      onboard: "18:00:00.0 onboard",
      unconfirmed: false,
    });
  });

  it("judges whether an entry's time has passed in UTC, by the offset", () => {
    const offset = { offsetS: 2, measuredAtMs: NOW_MS };

    expect(scheduleRows(REPORT, [PING, TX_OFF], PING_AT - 1000, offset)).toHaveLength(1);
  });

  it("drops entries whose time has passed: they have run or been skipped", () => {
    expect(scheduleRows(REPORT, [PING, TX_OFF], PING_AT, null).map((row) => row.command)).toEqual([
      "TX_OFF",
    ]);
  });
});

const STATIONS = [{ id: "plana", name: "Plana" }] as GroundStation[];

describe("the report line", () => {
  it("says when the list was made, through which station, and how many entries", () => {
    expect(reportLine(REPORT, "PLANA")).toBe("Reported 14:32:07 UTC via PLANA · 2 entries");
    expect(reportLine({ ...REPORT, entries: REPORT.entries.slice(1) }, null)).toBe(
      "Reported 14:32:07 UTC · 1 entry",
    );
  });

  it("finds the station from the Pass in progress or the last one", () => {
    const passes = {
      kind: "passes",
      passes: [{ station_id: "plana", aos: "2026-10-29T14:28:00Z", los: "2026-10-29T14:38:00Z" }],
    } as unknown as PassList;
    const at = REPORT.generationMs;

    expect(stationAt(at, passes, [], STATIONS)).toBe("PLANA");
    const last = [{ station_id: "plana", los: "2026-10-29T14:38:00Z" }] as never[];
    expect(stationAt(at, null, last, STATIONS)).toBe("PLANA");
    expect(stationAt(at, null, [], STATIONS)).toBeNull();
  });
});

const CONTACT = {
  line: "",
  warning: false,
  sendBlocked: "No uplink station in contact.",
  target: null,
  nextUplink: "PLANA in 1:23:45",
} satisfies CommandingContactView;

describe("what the table says without rows", () => {
  it("asks for a list at the next pass before any has come down", () => {
    expect(scheduleNotice(null, [], CONTACT)).toBe(
      "No list from the spacecraft yet. Request one during the next pass: PLANA in 1:23:45.",
    );
    expect(scheduleNotice(null, [], { ...CONTACT, sendBlocked: null, nextUplink: null })).toBe(
      "No list from the spacecraft yet. Request one now, during this pass.",
    );
  });

  it("says when the Onboard Schedule is empty", () => {
    expect(scheduleNotice({ ...REPORT, entries: [] }, [], CONTACT)).toBe(
      "The Onboard Schedule is empty. Add an entry to time-tag a Command.",
    );
    expect(scheduleNotice(REPORT, [{} as never], CONTACT)).toBeNull();
  });
});

describe("the run time field", () => {
  it("refuses an empty, malformed, impossible or past time, with an example", () => {
    for (const text of [
      "",
      "18:00",
      "2026-02-30 18:00:00",
      "2026-10-29 24:00:00",
      "2026-10-29 14:00:00",
    ]) {
      expect(runTimeProblem(text, NOW_MS)).toBe(
        "Enter a time after now, as 2026-10-29 15:00:00 UTC",
      );
    }
    expect(runTimeProblem("2026-10-29 18:00:00", NOW_MS)).toBeNull();
  });
});

describe("the schedule's state", () => {
  it("is green and offers Disable while enabled, grey and offers Enable while disabled", () => {
    expect(scheduleStateView("ENABLED", "NOMINAL")).toEqual({
      chip: "ENABLED",
      tone: "nominal",
      line: null,
      action: "disable",
    });
    expect(scheduleStateView("DISABLED", "NOMINAL")).toMatchObject({
      tone: "neutral",
      action: "enable",
    });
  });

  it("says why it is suspended, and offers Enable only once back in NOMINAL", () => {
    expect(scheduleStateView("SUSPENDED", "SAFE")).toEqual({
      chip: "SUSPENDED",
      tone: "warning",
      line: "Suspended: the spacecraft is in safe mode. Entries that fall due are skipped.",
      action: null,
    });
    expect(scheduleStateView("SUSPENDED", "NOMINAL")).toMatchObject({
      line: "Suspended since safe mode. Enable the schedule to run entries again.",
      action: "enable",
    });
  });

  it("shows nothing before Yamcs has a value", () => {
    expect(scheduleStateView(undefined, undefined)).toBeNull();
  });
});

describe("a Transmit window", () => {
  const passes = {
    kind: "passes",
    passes: [
      {
        id: "later",
        station_id: "plana",
        aos: "2026-10-29T18:32:00Z",
        los: "2026-10-29T18:41:00Z",
        maintenance: null,
      },
      {
        id: "soon",
        station_id: "plana",
        aos: "2026-10-29T14:43:00Z",
        los: "2026-10-29T14:52:00Z",
        maintenance: null,
      },
      {
        id: "over",
        station_id: "plana",
        aos: "2026-10-29T13:00:00Z",
        los: "2026-10-29T13:09:00Z",
        maintenance: null,
      },
      {
        id: "tomorrow",
        station_id: "plana",
        aos: "2026-10-30T15:00:00Z",
        los: "2026-10-30T15:08:00Z",
        maintenance: null,
      },
    ],
  } as unknown as PassList;

  it("offers the next 24 hours' passes not yet over, soonest first", () => {
    expect(windowPasses(passes, STATIONS, NOW_MS).map((pass) => pass.label)).toEqual([
      "PLANA 14:43 to 14:52 UTC",
      "PLANA 18:32 to 18:41 UTC",
    ]);
  });

  it("switches on before AOS and off after LOS, by the margins", () => {
    const [, later] = windowPasses(passes, STATIONS, NOW_MS);

    expect(transmitWindow(later, 5, 5, NOW_MS)).toEqual({
      onAtMs: Date.parse("2026-10-29T18:27:00Z"),
      offAtMs: Date.parse("2026-10-29T18:46:00Z"),
      problem: null,
    });
  });

  it("refuses a Pass that starts too soon to switch on in time", () => {
    const [soon] = windowPasses(passes, STATIONS, NOW_MS);

    expect(transmitWindow(soon, 5, 5, NOW_MS).problem).toBe(
      "This Pass starts too soon to switch on 5 min before AOS. Choose a later Pass.",
    );
    expect(transmitWindow(soon, 2, 5, NOW_MS).problem).toBeNull();
  });

  it("takes whole minutes from 0 to 30 as margins", () => {
    for (const text of ["", "-1", "31", "2.5", "five"]) {
      expect(marginProblem(text)).toBe("Enter whole minutes from 0 to 30");
    }
    expect(marginProblem("0")).toBeNull();
    expect(marginProblem("30")).toBeNull();
  });

  it("marks TX ON and TX OFF rows as half of a window", () => {
    expect(
      scheduleRows(REPORT, [PING, TX_OFF], NOW_MS, null).map((row) => row.transmitter),
    ).toEqual([false, true]);
  });
});
