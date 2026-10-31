import { describe, expect, it } from "vitest";

import { parseScenarios } from "./instructorApi";
import { scenarioLine } from "./instructorView";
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
