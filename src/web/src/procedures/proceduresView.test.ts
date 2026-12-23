import { describe, expect, it } from "vitest";

import {
  parseActiveRun,
  parseProcedures,
  parseRun,
  parseRunSummaries,
  type TelemetryCheck,
} from "./proceduresApi";
import type { HistoryRow } from "../commanding/commandingView";
import {
  checkView,
  commandStepView,
  headerLine,
  lastRunText,
  pastRunRows,
  rangeText,
  startProblem,
  stepRows,
  stepText,
  stepValues,
  valueText,
} from "./proceduresView";
import { RECORDED_RUNS } from "./recordedRuns";

const procedures = parseProcedures(RECORDED_RUNS.procedures);
const active = parseRun(RECORDED_RUNS.activeRun);
const aborted = parseRun(RECORDED_RUNS.abortedRun);
const waiting = parseRun(RECORDED_RUNS.waitingRun);

const check = (fields: Partial<TelemetryCheck>): TelemetryCheck => ({
  kind: "check",
  parameter: "BAT_SOC",
  min: null,
  max: null,
  labels: null,
  note: null,
  ...fields,
});

describe("parsing the ops service's answers", () => {
  it("reads the Procedures, the broken one with its problem", () => {
    expect(procedures.map((each) => [each.id, each.problem])).toEqual([
      ["broken", "step 4 has no kind"],
      ["dump-the-onboard-store", null],
    ]);
    expect(procedures[1].steps.map((step) => step.kind)).toEqual([
      "check",
      "instruction",
      "command",
      "instruction",
      "check",
      "check",
    ]);
  });

  it("reads no active run as null", () => {
    expect(parseActiveRun(RECORDED_RUNS.noRun)).toBeNull();
  });

  it("refuses answers of the wrong shape", () => {
    expect(() => parseProcedures({})).toThrow();
    expect(() =>
      parseProcedures([{ ...RECORDED_RUNS.procedures[0], steps: [{ kind: "x" }] }]),
    ).toThrow();
    expect(() => parseRun({ ...RECORDED_RUNS.activeRun, outcome: "PAUSED" })).toThrow();
    expect(() => parseRun({ ...RECORDED_RUNS.activeRun, step_records: [] })).toThrow();
    expect(() => parseActiveRun("none")).toThrow();
  });
});

describe("the run card's steps", () => {
  it("shows the done steps with their outcome, the current one, and the rest to come", () => {
    const rows = stepRows(active);

    expect(rows.map((row) => [row.number, row.state, row.outcome, row.tone, row.doneAt])).toEqual([
      ["1", "done", "PASS", "nominal", "14:02:51"],
      ["2", "done", "SIGNED OFF", "nominal", "14:03:26"],
      ["3", "done", "SKIPPED", "warning", "14:03:46"],
      ["4", "done", "SIGNED OFF", "nominal", "14:04:01"],
      ["5", "current", null, null, null],
      ["6", "later", null, null, null],
    ]);
    expect(rows[0].value).toBe("214");
    expect(rows[2].reason).toBe("No Pass long enough");
  });

  it("shows an aborted run with no current step", () => {
    expect(stepRows(aborted).map((row) => row.state)).toEqual([
      "done",
      "done",
      "done",
      "done",
      "later",
      "later",
    ]);
  });

  it("puts each kind of step in one line", () => {
    expect(stepRows(active).map((row) => row.text)).toEqual([
      "STORE_COUNT at least 1",
      "Find the LOS of the last Pass on Ground Stations.",
      "DUMP · from (you fill it in), to (you fill it in)",
      "Confirm the dumped samples on Telemetry.",
      "BAT_SOC between 30 and 100%",
      "OBC_MODE NOMINAL",
    ]);
    expect(stepText({ kind: "command", name: "PING", args: {}, note: null })).toBe("PING");
    expect(
      stepText({ kind: "command", name: "SET_MODE", args: { mode: "NOMINAL" }, note: null }),
    ).toBe("SET_MODE · mode NOMINAL");
  });
});

describe("the current Telemetry check", () => {
  it("waits past a value received before the step opened", () => {
    const [storeCheck] = waiting.steps;
    if (storeCheck.kind !== "check") throw new Error("Step 1 is a check");

    expect(checkView(storeCheck, waiting.reading, waiting.step_records[0].opened_at)).toEqual({
      kind: "waiting",
      line: "Waiting for a value received after 14:02:11 UTC",
    });
  });

  it("shows the first fresh value with its unit and PASS", () => {
    const chargeCheck = active.steps[4];
    if (chargeCheck.kind !== "check") throw new Error("Step 5 is a check");

    expect(checkView(chargeCheck, active.reading, active.step_records[4].opened_at)).toEqual({
      kind: "fresh",
      value: "88.25%",
      outcome: "PASS",
      tone: "nominal",
      line: "Received 14:04:06 UTC",
    });
  });

  it("writes a recorded value with its parameter's unit", () => {
    expect(valueText("18.2", "BAT_SOC")).toBe("18.2%");
    expect(valueText("41.5", "BAT_T")).toBe("41.5 °C");
    expect(valueText("NOMINAL", "OBC_MODE")).toBe("NOMINAL");
    expect(valueText("214", "STORE_COUNT")).toBe("214");
  });
});

describe("a Telemetry check's range in words", () => {
  it("names the bounds with the parameter's unit", () => {
    expect(rangeText(check({ min: 30 }))).toBe("at least 30%");
    expect(rangeText(check({ parameter: "BAT_T", max: 45 }))).toBe("at most 45 °C");
    expect(rangeText(check({ parameter: "BAT_T", min: 0, max: 45 }))).toBe("between 0 and 45 °C");
    expect(rangeText(check({ parameter: "STORE_COUNT", max: 0 }))).toBe("at most 0");
  });

  it("names an enumeration's labels", () => {
    expect(rangeText(check({ parameter: "OBC_MODE", labels: ["NOMINAL"] }))).toBe("NOMINAL");
    expect(rangeText(check({ parameter: "ADCS_MODE", labels: ["SUN", "NADIR"] }))).toBe(
      "SUN or NADIR",
    );
  });
});

describe("the header and Start", () => {
  it("names the active run and its step", () => {
    expect(headerLine(active)).toBe("Running: Dump the Onboard store v1 · step 5 of 6");
    expect(headerLine(null)).toBe("No run active");
  });

  it("says why a Procedure can't be started", () => {
    expect(startProblem(procedures[0], null)).toBe("Can't be run: step 4 has no kind");
    expect(startProblem(procedures[1], active)).toBe(
      "Finish or abort Dump the Onboard store first.",
    );
    expect(startProblem(procedures[1], null)).toBeNull();
  });
});

describe("a Command step", () => {
  const row = (stage: HistoryRow["stage"]): HistoryRow => ({
    id: "ping-1",
    command: "PING",
    arguments: "",
    values: {},
    sentAt: "15:31:02",
    sentMs: Date.parse("2026-10-30T15:31:02Z"),
    stage,
    message: "",
    sequenceCount: 412,
    steps: [],
    runAtMs: null,
    run: null,
    automatic: false,
    by: null,
  });

  it("is unsent until ops records its Command", () => {
    expect(commandStepView(null, [row("COMPLETED")])).toEqual({ phase: "unsent" });
  });

  it("waits for the history to list a sent Command", () => {
    expect(commandStepView("ping-1", [])).toEqual({ phase: "sent", row: null, ended: false });
    expect(commandStepView("ping-1", null)).toEqual({ phase: "sent", row: null, ended: false });
  });

  it("can be signed off once its verification has ended, however it ended", () => {
    for (const stage of ["SENT", "ACCEPTED"] as const) {
      expect(commandStepView("ping-1", [row(stage)])).toMatchObject({ ended: false });
    }
    for (const stage of ["COMPLETED", "FAILED", "TIMED OUT", "REMOVED"] as const) {
      expect(commandStepView("ping-1", [row(stage)])).toMatchObject({ ended: true });
    }
  });

  it("starts the form with the Procedure's arguments, an open one empty", () => {
    const dump = procedures[1].steps[2];
    if (dump.kind !== "command") throw new Error("Step 3 is a Command");

    expect(stepValues(dump)).toEqual({ from: "", to: "" });
    expect(
      stepValues({ kind: "command", name: "SET_MODE", args: { mode: "NOMINAL" }, note: null }),
    ).toEqual({
      mode: "NOMINAL",
    });
  });
});

describe("the past runs", () => {
  const runs = parseRunSummaries(RECORDED_RUNS.pastRuns);
  const sameDay = Date.parse("2026-10-30T18:00:00Z");

  it("lists each run with its Procedure, times and outcome", () => {
    expect(pastRunRows(runs, sameDay)).toEqual([
      {
        id: runs[0].id,
        procedure: "Dump the Onboard store v1",
        started: "14:02:11",
        ended: "14:04:56",
        outcome: "ABORTED",
        tone: "warning",
      },
    ]);
  });

  it("names the day of a run from another day, and an active run as running", () => {
    const active = { ...runs[0], ended_at: null, outcome: "ACTIVE" as const };

    expect(pastRunRows([active], Date.parse("2026-10-31T08:00:00Z"))[0]).toMatchObject({
      started: "2026-10-30 14:02:11",
      ended: "Running",
      tone: "info",
    });
  });

  it("says when each Procedure last ran", () => {
    expect(procedures.map((procedure) => lastRunText(procedure, sameDay))).toEqual([
      "Never run",
      "Last run 14:02:11 · ABORTED",
    ]);
  });

  it("refuses a run of the wrong shape", () => {
    expect(() => parseRunSummaries([{ ...runs[0], outcome: "PAUSED" }])).toThrow();
    expect(() =>
      parseProcedures([{ ...RECORDED_RUNS.procedures[1], last_run: { id: "one" } }]),
    ).toThrow();
  });
});
