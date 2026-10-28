import { describe, expect, it } from "vitest";

import { isLost } from "./usePoll";

describe("isLost", () => {
  it("is not lost until 3 seconds have passed without an answer", () => {
    expect(isLost({ latest: null, lastAnswerAtMs: 10_000, checkedAtMs: 12_999 })).toBe(false);
  });

  it("is lost once 3 seconds have passed without an answer", () => {
    expect(isLost({ latest: "old", lastAnswerAtMs: 10_000, checkedAtMs: 13_000 })).toBe(true);
  });
});
