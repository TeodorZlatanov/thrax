import { describe, expect, it } from "vitest";

import { timeLeft } from "./accountFields";
import { addressAfterSignIn } from "./afterSignIn";

const origin = "http://localhost:8080";
const after = (then: string) =>
  addressAfterSignIn({ origin, search: `?then=${encodeURIComponent(then)}` });

describe("addressAfterSignIn", () => {
  it("leads on to Yamcs's web interface", () => {
    expect(after("/yamcs")).toBe("/yamcs");
    expect(after("/yamcs/links?c=thrax")).toBe("/yamcs/links?c=thrax");
  });

  it("never leads out of Thrax, or to anything else", () => {
    const crafted = [
      "https://example.com/yamcs/",
      "//example.com/yamcs/",
      "/\\example.com/yamcs/",
      "javascript:alert(1)",
      "/yamcs/../api/ops/logbook",
      "/yamcsish",
      "/telemetry",
    ];
    expect(crafted.map(after)).toEqual(crafted.map(() => null));
    expect(addressAfterSignIn({ origin, search: "" })).toBeNull();
  });
});

describe("timeLeft", () => {
  it("counts down in minutes and seconds, and ends", () => {
    expect(timeLeft(702_000, 0)).toBe("11:42");
    expect(timeLeft(5_000, 0)).toBe("0:05");
    expect(timeLeft(5_000, 5_000)).toBeNull();
  });
});
