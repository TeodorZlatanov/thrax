import { describe, expect, it } from "vitest";

import { parseLiveStart, parseRunOrNone, parseScenarios } from "./instructorApi";
import { endedLine, liveValueLine, scenarioLine, timeLeftText } from "./instructorView";
import { RECORDED_SCENARIOS } from "./recordedScenarios";

describe("the Scenario list", () => {
  const [quietDay, broken] = parseScenarios(RECORDED_SCENARIOS);

  it("says a runnable Scenario's length, Faults, start and last run", () => {
    expect(scenarioLine(quietDay)).toBe(
      "24 h · No Faults · Starts 2026-10-29 23:40 UTC · Not run yet",
    );
    expect(scenarioLine({ ...quietDay, last_run_ended_at: "2026-10-31T11:05:00Z" })).toBe(
      "24 h · No Faults · Starts 2026-10-29 23:40 UTC · Last run ended 2026-10-31 11:05 UTC",
    );
  });

  it("leaves out what a file that can't be run doesn't give", () => {
    expect(broken.problem).toBe("fault 1: Faults come in Stage 21");
    expect(scenarioLine({ ...broken, length_hours: 1.5 })).toBe("1.5 h · No Faults · Not run yet");
  });

  it("refuses an answer that isn't a Scenario list", () => {
    expect(() => parseScenarios([{ id: "quiet-day" }])).toThrow("Not Scenarios");
    expect(() => parseScenarios({})).toThrow("Not Scenarios");
  });
});

describe("a run", () => {
  const run = parseRunOrNone({
    id: 1,
    scenario_id: "quiet-day",
    scenario_version: 1,
    scenario: { title: "Quiet day", length_hours: 24, start: {} },
    started_from: "file",
    started_at: "2026-10-31T10:47:05Z",
    ended_at: null,
    clock_start: "2026-10-29T23:40:00Z",
    clock_end: null,
    ended_by: null,
  }).run!;

  it("says the time left of its planned length on the Scenario clock", () => {
    expect(timeLeftText(run, Date.parse("2026-10-30T00:28:00Z"))).toBe("23 h 12 min left");
    expect(timeLeftText(run, Date.parse("2026-10-30T23:20:30Z"))).toBe("20 min left");
    expect(timeLeftText(run, Date.parse("2026-10-31T01:00:00Z"))).toBe("0 min left");
  });

  it("says when it ended, and why only when its Simulator restarted", () => {
    expect(endedLine(run)).toBeNull();
    const ended = { ...run, clock_end: "2026-10-30T23:40:00Z", ended_by: "plan" as const };
    expect(endedLine(ended)).toBe("Quiet day v1 ended at 2026-10-30 23:40 Scenario time.");
    expect(endedLine({ ...ended, ended_by: "restart" })).toBe(
      "Quiet day v1 ended at 2026-10-30 23:40 Scenario time. The Scenario Simulator restarted, which lost the run.",
    );
  });

  it("takes null between runs and refuses anything else", () => {
    expect(parseRunOrNone(null)).toEqual({ run: null });
    expect(() => parseRunOrNone({ id: 1 })).toThrow("Not a Scenario run");
  });
});

describe("the Live Mission's start", () => {
  const live = parseLiveStart({
    epoch: "2026-10-31T11:00:00Z",
    element_set_epoch: "2026-10-30T17:18:09.980640Z",
    values: [
      { parameter: "BAT_SOC", value: 78.5, received_at: "2026-10-31T09:20:04Z" },
      { parameter: "HEATER_MODE", value: null, received_at: null },
    ],
    problem: "HEATER_MODE has never been received",
  });

  it("lists each value with when it was received, or that it never was", () => {
    expect(live.values.map(liveValueLine)).toEqual([
      "BAT_SOC 78.5 · as received at 09:20 UTC",
      "HEATER_MODE · never received",
    ]);
  });

  it("refuses an answer that isn't one", () => {
    expect(() => parseLiveStart({ epoch: "now" })).toThrow("Not a Live start");
  });
});
