import { afterEach, describe, expect, it, vi } from "vitest";

import { BALKAN_2 } from "../mission/fleetApi";
import { freeColours, lookUp, nameProblem, noradIdOf, simName } from "./fleetChanges";
import { parseNewestValue } from "./fleetStatus";

afterEach(() => vi.unstubAllGlobals());

describe("adding a spacecraft", () => {
  it("takes only a catalogue number", () => {
    expect(noradIdOf(" 69903 ")).toBe(69903);
    for (const wrong of ["", "0", "-5", "69903x", "6.5", "1234567890"]) {
      expect(noradIdOf(wrong)).toBeNull();
    }
  });

  it("offers the satellite's name with -SIM, in what a name allows", () => {
    expect(simName("BALKAN-3")).toBe("BALKAN-3-SIM");
    expect(simName("ISS (ZARYA)")).toBe("ISS ZARYA-SIM");
    expect(simName("COSMOS 2251 DEB FRAGMENT 12345")).toBe("COSMOS 2251 DEB FRAG-SIM");
    for (const offered of ["BALKAN-3", "ISS (ZARYA)", "COSMOS 2251 DEB FRAGMENT 12345"]) {
      expect(nameProblem(simName(offered), [])).toBeNull();
    }
  });

  it("refuses a name without -SIM, and one already taken", () => {
    expect(nameProblem("BALKAN-3", [])).toMatch("ending in -SIM");
    expect(nameProblem("BALKAN-2-SIM", [BALKAN_2])).toBe("There is a BALKAN-2-SIM already");
  });

  it("offers the colours no flying spacecraft has", () => {
    expect(freeColours([BALKAN_2])).not.toContain("white");
    expect(freeColours([{ ...BALKAN_2, retiredAt: "2026-12-19T00:00:00Z" }])).toContain("white");
  });

  it("gives Flight Dynamics' own reason when a number can't be found", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({ detail: "CelesTrak has no orbit for 12345." }, { status: 404 }),
      ),
    );

    await expect(lookUp(12345)).rejects.toThrow("CelesTrak has no orbit for 12345.");
  });
});

describe("a spacecraft's newest value", () => {
  it("is a label, a number, or nothing before any Telemetry", () => {
    expect(parseNewestValue({ engValue: { type: "ENUMERATED", stringValue: "SAFE" } })).toEqual({
      value: "SAFE",
    });
    expect(parseNewestValue({ engValue: { type: "DOUBLE", doubleValue: 86.4 } }).value).toBe(86.4);
    expect(parseNewestValue({ id: { name: "BAT_SOC" } })).toEqual({ value: null });
  });
});
