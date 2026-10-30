import { describe, expect, it } from "vitest";

import { parseActiveRun, parseProcedures, parseRun, type TelemetryCheck } from "./proceduresApi";
import { headerLine, rangeText, startProblem, stepRows, stepText } from "./proceduresView";
import { RECORDED_RUNS } from "./recordedRuns";

const procedures = parseProcedures(RECORDED_RUNS.procedures);
const active = parseRun(RECORDED_RUNS.activeRun);
const aborted = parseRun(RECORDED_RUNS.abortedRun);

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
      ["1", "done", "SKIPPED", "warning", "14:02:51"],
      ["2", "done", "SIGNED OFF", "nominal", "14:03:26"],
      ["3", "current", null, null, null],
      ["4", "later", null, null, null],
      ["5", "later", null, null, null],
      ["6", "later", null, null, null],
    ]);
    expect(rows[0].reason).toBe("Read it on S3 instead");
  });

  it("shows an aborted run with no current step", () => {
    expect(stepRows(aborted).map((row) => row.state)).toEqual([
      "done",
      "done",
      "later",
      "later",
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
    expect(headerLine(active)).toBe("Running: Dump the Onboard store v1 · step 3 of 6");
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
