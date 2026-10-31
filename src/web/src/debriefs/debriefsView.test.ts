import { describe, expect, it } from "vitest";

import { parseDebrief, parseDebriefRuns } from "./debriefsApi";
import {
  compareHeads,
  compareRows,
  duration,
  faultLine,
  rowTime,
  runLine,
  scenarioChoices,
} from "./debriefsView";

const RUN = {
  id: 12,
  scenario_id: "cold-night",
  title: "Cold night",
  version: 1,
  started_at: "2026-10-31T12:05:00Z",
  ended_at: "2026-10-31T13:10:00Z",
  clock_start: "2026-10-29T23:40:00Z",
  clock_end: "2026-10-30T11:40:00Z",
  ended_by: "plan",
  signed: false,
};

describe("S14's runs", () => {
  const [run] = parseDebriefRuns([RUN]);

  it("says when a run ran, its Scenario time and how it ended", () => {
    expect(runLine(run)).toBe(
      "Ran 31 Oct 12:05 UTC · Scenario time 29 Oct 23:40 UTC to 30 Oct 11:40 UTC · Planned end",
    );
    expect(runLine({ ...run, ended_by: "restart" })).toContain("Lost to a restart");
  });

  it("offers each Scenario once, by title", () => {
    expect(
      scenarioChoices([run, { ...run, id: 11 }, { ...run, scenario_id: "a", title: "Anything" }]),
    ).toEqual([
      { id: "a", title: "Anything" },
      { id: "cold-night", title: "Cold night" },
    ]);
  });
});

describe("a debrief's Faults", () => {
  const debrief = parseDebrief({
    run: RUN,
    faults: [
      {
        id: 3,
        fault: { kind: "heater_stuck", state: "OFF" },
        recovered_when: null,
        onset_at: "2026-10-30T02:07:19Z",
        source: "drawn",
        cleared_at: null,
        known_in_advance: false,
        came: true,
        detect_after_s: 2530,
        diagnose_after_s: null,
        recover_after_s: null,
      },
    ],
    timeline: [
      { at: "2026-10-30T02:07:19Z", side: "truth", text: "Fault: heater stuck OFF", opens: null },
      {
        at: "2026-10-30T02:49:29Z",
        side: "operator",
        text: "AN-0004 opened · Battery cold",
        opens: { kind: "anomaly", id: "4" },
      },
    ],
    reflection: null,
    comparison: [],
  });

  it("says what each Fault was and when it came, or that the run ended first", () => {
    const [fault] = debrief.faults;
    expect(faultLine(fault)).toBe("Heater stuck OFF · came 30 Oct 02:07 UTC");
    expect(faultLine({ ...fault, came: false })).toBe("Heater stuck OFF · The run ended before it");
  });

  it("gives a measured time as hours, minutes and seconds, or Not reached", () => {
    expect(duration(2530)).toBe("0:42:10");
    expect(duration(36_000.4)).toBe("10:00:00");
    expect(duration(null)).toBe("Not reached");
  });

  it("times the timeline's rows, with the day once past the run's first", () => {
    expect(debrief.timeline.map((row) => row.side)).toEqual(["truth", "operator"]);
    expect(rowTime("2026-10-29T23:58:00Z", RUN.clock_start)).toBe("23:58:00");
    expect(rowTime("2026-10-30T02:07:19Z", RUN.clock_start)).toBe("30 Oct 02:07:19");
  });

  it("takes a signed reflection, and refuses an answer that isn't a debrief", () => {
    const signed = parseDebrief({
      ...debrief,
      reflection: {
        went_well: "Found it in one Pass",
        do_differently: "Open the Anomaly sooner",
        signed_at: "2026-10-31T15:02:00Z",
      },
    });
    expect(signed.reflection?.went_well).toBe("Found it in one Pass");
    expect(() => parseDebrief({ run: RUN })).toThrow("Not a debrief");
  });
});

describe("Compare", () => {
  const times = (detect: number | null, diagnose: number | null, recover: number | null) => ({
    detect_after_s: detect,
    diagnose_after_s: diagnose,
    recover_after_s: recover,
  });
  const attempts = [
    {
      run_id: 14,
      started_at: "2026-10-31T15:00:00Z",
      faults: [
        { label: "heater stuck OFF", same: true, ...times(600, 1800, null) },
        { label: "array string lost", same: true, ...times(null, null, 7200) },
      ],
    },
    {
      run_id: 12,
      started_at: "2026-10-31T12:05:00Z",
      faults: [
        { label: "heater stuck OFF", same: true, ...times(2530, null, 9000) },
        { label: "different Fault", same: false, ...times(null, null, null) },
      ],
    },
  ];

  it("heads each Fault from this run, and gives each attempt's times beside them", () => {
    expect(compareHeads(attempts)).toEqual(["heater stuck OFF", "array string lost"]);
    expect(compareRows(attempts)).toEqual([
      {
        attempt: "This attempt",
        cells: ["0:10:00", "0:30:00", "Not reached", "Not reached", "Not reached", "2:00:00"],
      },
      {
        attempt: "Ran 31 Oct 12:05 UTC",
        cells: ["0:42:10", "Not reached", "2:30:00", "different Fault", "", ""],
      },
    ]);
  });
});
