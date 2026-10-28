import { describe, expect, it } from "vitest";

import { formatLookAhead } from "./lookAhead";

describe("formatLookAhead", () => {
  it.each([
    [0, "Now"],
    [1, "+1 min"],
    [45, "+45 min"],
    [60, "+1 h"],
    [200, "+3 h 20 min"],
    [1440, "+24 h"],
  ])("reads %i minutes as %s", (minutes, text) => {
    expect(formatLookAhead(minutes)).toBe(text);
  });
});
