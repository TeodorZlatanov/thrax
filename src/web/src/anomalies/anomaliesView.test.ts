import { describe, expect, it } from "vitest";

import { parseAnomalies, parseAnomaly } from "./anomaliesApi";
import { anomalyName, anomalyRows, headerLine, historyLines, stateActions } from "./anomaliesView";
import { RECORDED_ANOMALIES } from "./recordedAnomalies";

const list = parseAnomalies(RECORDED_ANOMALIES.anomalies);
const investigating = parseAnomaly(RECORDED_ANOMALIES.investigating);
const closed = parseAnomaly(RECORDED_ANOMALIES.closed);
const SAME_DAY = Date.parse("2026-10-31T12:00:00Z");

describe("parsing the ops service's Anomalies", () => {
  it("reads the list and one Anomaly with its evidence", () => {
    expect(list.map((each) => each.state)).toEqual(["INVESTIGATING", "OPEN", "CLOSED"]);
    expect(investigating.views.map((view) => view.parameter)).toEqual(["BAT_T"]);
    expect(investigating.links.map((link) => link.kind)).toEqual(["alarm", "entry", "run"]);
    expect(closed.resolution).toBe("Timed out between passes");
  });

  it("refuses answers of the wrong shape", () => {
    expect(() =>
      parseAnomalies([{ ...RECORDED_ANOMALIES.anomalies[0], state: "PARKED" }]),
    ).toThrow();
    expect(() =>
      parseAnomaly({ ...RECORDED_ANOMALIES.investigating, views: [{ id: 1 }] }),
    ).toThrow();
    expect(() =>
      parseAnomaly({ ...RECORDED_ANOMALIES.investigating, links: [{ kind: "note" }] }),
    ).toThrow();
  });
});

describe("S12's list", () => {
  it("names each Anomaly by its number", () => {
    expect(anomalyName(7)).toBe("AN-0007");
    expect(anomalyName(12345)).toBe("AN-12345");
  });

  it("counts them by state in the header", () => {
    expect(headerLine(list)).toBe("1 open · 1 investigating · 1 closed");
    expect(headerLine([])).toBe("No Anomalies");
  });

  it("gives each row its name, state chip in its colour, and times", () => {
    expect(anomalyRows(list, SAME_DAY)).toEqual([
      {
        number: 1,
        name: "AN-0001",
        title: "Battery cold after HEATER OFF",
        state: "INVESTIGATING",
        tone: "info",
        opened: "09:00:00",
        changed: "09:15:00",
      },
      {
        number: 2,
        name: "AN-0002",
        title: "Frames lost at Plana",
        state: "OPEN",
        tone: "warning",
        opened: "09:05:00",
        changed: "09:05:00",
      },
      {
        number: 3,
        name: "AN-0003",
        title: "Command failed: TX_OFF",
        state: "CLOSED",
        tone: "",
        opened: "09:10:00",
        changed: "09:25:00",
      },
    ]);
    expect(anomalyRows(list, Date.parse("2026-11-01T08:00:00Z"))[0].opened).toBe(
      "2026-10-31 09:00:00",
    );
  });
});

describe("an Anomaly's card", () => {
  it("offers the changes its state allows", () => {
    expect(stateActions("OPEN")).toEqual(["investigate", "close"]);
    expect(stateActions("INVESTIGATING")).toEqual(["close"]);
    expect(stateActions("CLOSED")).toEqual(["reopen"]);
  });

  it("lists its history, oldest first, with a closing's resolution", () => {
    expect(historyLines(investigating, SAME_DAY)).toEqual([
      "09:00:00 · opened",
      "09:15:00 · INVESTIGATING",
    ]);
    expect(historyLines(closed, SAME_DAY)).toEqual([
      "09:10:00 · opened",
      "09:25:00 · CLOSED · Timed out between passes",
    ]);
  });
});
