import { describe, expect, it } from "vitest";

import { parseTimeText } from "./timeText";

const AT = Date.UTC(2026, 9, 29, 18, 0, 0);

describe("parseTimeText", () => {
  it("reads a UTC time with or without its zone", () => {
    expect(parseTimeText("2026-10-29 18:00:00")).toBe(AT);
    expect(parseTimeText(" 2026-10-29 18:00:00 UTC ")).toBe(AT);
    expect(parseTimeText("2026-10-29T18:00:00Z")).toBe(AT);
  });

  it("refuses a malformed or impossible time", () => {
    for (const text of [
      "",
      "18:00",
      "2026-02-30 18:00:00",
      "2026-10-29 24:00:00",
      "2026-10-29 18:60:00",
    ]) {
      expect(parseTimeText(text)).toBeNull();
    }
  });
});
