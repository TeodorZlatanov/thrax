import { describe, expect, it } from "vitest";

import { parseWatchdogs, watchdogLine } from "./watchdog";

const NOW = Date.parse("2026-12-22T12:54:00Z");
const HOUR = 3_600_000;
const runningOut = (hours: number) => ({ known: true, runsOutAtMs: NOW + hours * HOUR });

describe("watchdogLine", () => {
  it("says how long is left, and when it runs out", () => {
    expect(watchdogLine(runningOut(31 + 20 / 60), "NOMINAL", NOW)).toEqual({
      kind: "running",
      left: "31 h 20 min",
      at: "23 Dec 20:14 UTC",
      tone: "",
    });
  });

  it("is a warning with less than 12 hours left", () => {
    expect(watchdogLine(runningOut(12), "NOMINAL", NOW)).toMatchObject({ tone: "" });
    expect(watchdogLine(runningOut(11.99), "NOMINAL", NOW)).toMatchObject({
      left: "11 h 59 min",
      tone: "warning",
    });
    expect(watchdogLine(runningOut(0.25), "NOMINAL", NOW)).toMatchObject({ left: "15 min" });
  });

  it.each([{ known: true, runsOutAtMs: null }, runningOut(0), runningOut(-3)])(
    "expects SAFE once it has run out",
    (state) => {
      expect(watchdogLine(state, "NOMINAL", NOW)).toEqual({
        kind: "text",
        text: "Ran out · expect SAFE at the next Pass",
        tone: "warning",
      });
    },
  );

  it("counts nothing down in safe mode", () => {
    expect(watchdogLine(runningOut(5), "SAFE", NOW)).toEqual({
      kind: "text",
      text: "In safe mode",
      tone: "",
    });
  });

  it("never guesses", () => {
    expect(watchdogLine(undefined, "NOMINAL", NOW)).toBeNull();
    expect(watchdogLine({ known: false, runsOutAtMs: null }, "NOMINAL", NOW)).toMatchObject({
      text: "Not known · Retrying.",
    });
  });
});

describe("parseWatchdogs", () => {
  it("reads each spacecraft's by its mission", () => {
    const watchdogs = parseWatchdogs([
      { mission: "live", known: true, runs_out_at: "2026-12-23T20:14:00Z" },
      { mission: "live-62611", known: false, runs_out_at: null },
    ]);
    expect(watchdogs.get("live")).toEqual(runningOut(31 + 20 / 60));
    expect(watchdogs.get("live-62611")).toEqual({ known: false, runsOutAtMs: null });
  });

  it.each([
    {},
    [{ mission: "live", known: true }],
    [{ mission: "live", known: true, runs_out_at: "soon" }],
  ])("refuses another shape", (body) => {
    expect(() => parseWatchdogs(body)).toThrow("ops sent an unexpected");
  });
});
