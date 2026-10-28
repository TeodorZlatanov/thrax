import { describe, expect, it } from "vitest";

import { formatAltitude, formatLatitude, formatLongitude, formatSpeed } from "./formatPosition";

describe("position formatting", () => {
  it("shows latitude to three decimals with its hemisphere", () => {
    expect(formatLatitude(4.53907)).toBe("4.539° N");
    expect(formatLatitude(-82.6)).toBe("82.600° S");
  });

  it("shows longitude to three decimals with east or west", () => {
    expect(formatLongitude(-110.63952)).toBe("110.640° W");
    expect(formatLongitude(23.1)).toBe("23.100° E");
  });

  it("shows altitude in km to one decimal", () => {
    expect(formatAltitude(504.2044)).toBe("504.2 km");
  });

  it("shows speed in km/s to three decimals", () => {
    expect(formatSpeed(7.61234)).toBe("7.612 km/s");
  });
});
