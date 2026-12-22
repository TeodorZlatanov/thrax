import { describe, expect, it } from "vitest";

import { automaticPassLine, parseAutomaticPasses } from "./automaticPasses";

const ANSWER = [
  { mission: "live", known: true, last: null },
  {
    mission: "live-62611",
    known: true,
    last: {
      at: "2026-12-22T10:42:07Z",
      station: "Svalbard",
      ping: "COMPLETED",
      dump: { outcome: "COMPLETED" },
    },
  },
  { mission: "live-69903", known: false, last: null },
];

function endedOf(ping: string | null, dump: { outcome: string | null } | null): string | undefined {
  const passes = parseAutomaticPasses([{ ...ANSWER[1], last: { ...ANSWER[1].last, ping, dump } }]);
  const line = automaticPassLine(passes.get("live-62611"), true);
  return line?.kind === "last" ? line.ended : undefined;
}

describe("the last Automatic Pass on a Spacecraft card", () => {
  it("names the station, the time and how it ended", () => {
    const passes = parseAutomaticPasses(ANSWER);

    expect(automaticPassLine(passes.get("live-62611"), true)).toEqual({
      kind: "last",
      station: "SVALBARD",
      time: "10:42",
      ended: "PING, DUMP completed",
    });
  });

  it("says how far a Pass got when it didn't finish", () => {
    expect(endedOf(null, null)).toBe("PING on its way");
    expect(endedOf("TIMED OUT", null)).toBe("PING timed out");
    expect(endedOf("COMPLETED", null)).toBe("PING completed");
    expect(endedOf("COMPLETED", { outcome: null })).toBe("PING completed, DUMP on its way");
    expect(endedOf("COMPLETED", { outcome: "FAILED" })).toBe("PING completed, DUMP failed");
  });

  it("says when there was none, when it isn't known, and when the switch is off", () => {
    const passes = parseAutomaticPasses(ANSWER);

    expect(automaticPassLine(passes.get("live"), true)).toEqual({
      kind: "text",
      text: "No Automatic Pass yet",
    });
    expect(automaticPassLine(passes.get("live-69903"), true)).toEqual({
      kind: "text",
      text: "Last Automatic Pass unknown · Retrying.",
    });
    expect(automaticPassLine(passes.get("live-62611"), false)).toEqual({
      kind: "text",
      text: "You fly this spacecraft by hand",
    });
  });

  it("says nothing before ops has answered for the spacecraft", () => {
    expect(automaticPassLine(undefined, true)).toBeNull();
  });

  it("refuses an answer that isn't one", () => {
    expect(() => parseAutomaticPasses({})).toThrow("Automatic Passes answer");
    expect(() => parseAutomaticPasses([{ mission: "live", known: "yes", last: null }])).toThrow(
      "Automatic Pass of a spacecraft",
    );
    expect(() =>
      parseAutomaticPasses([{ ...ANSWER[1], last: { ...ANSWER[1].last, ping: "LOST" } }]),
    ).toThrow("last Automatic Pass");
  });
});
