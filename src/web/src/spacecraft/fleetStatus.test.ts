import { describe, expect, it } from "vitest";

import { modeTone } from "./fleetStatus";

describe("a Mode's tone", () => {
  it("is green for NOMINAL, amber for SAFE, and plain before any Telemetry", () => {
    expect(modeTone("NOMINAL")).toBe("nominal");
    expect(modeTone("SAFE")).toBe("warning");
    expect(modeTone(null)).toBe("");
  });
});
