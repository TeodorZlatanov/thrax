import { afterEach, describe, expect, it, vi } from "vitest";

import { ALL_STATIONS, filterShows, readPassFilter, savePassFilter } from "./passFilter";

const STATIONS = ["plana", "svalbard", "dubbo"];

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("the pass filter", () => {
  it("shows every station by default", () => {
    expect(readPassFilter(STATIONS)).toEqual(ALL_STATIONS);
  });

  it("remembers one station", () => {
    savePassFilter({ kind: "station", stationId: "plana" });

    expect(readPassFilter(STATIONS)).toEqual({ kind: "station", stationId: "plana" });
  });

  it("forgets the station when set back to every station", () => {
    savePassFilter({ kind: "station", stationId: "plana" });
    savePassFilter(ALL_STATIONS);

    expect(readPassFilter(STATIONS)).toEqual(ALL_STATIONS);
  });

  it("falls back to every station for a station that isn't in the catalogue", () => {
    localStorage.setItem("thrax.orbitTracking.passFilter", "wallops");

    expect(readPassFilter(STATIONS)).toEqual(ALL_STATIONS);
  });

  it("falls back to every station when storage can't be read", () => {
    savePassFilter({ kind: "station", stationId: "plana" });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });

    expect(readPassFilter(STATIONS)).toEqual(ALL_STATIONS);
  });

  it("doesn't throw when storage can't be written", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });

    expect(() => savePassFilter({ kind: "station", stationId: "plana" })).not.toThrow();
  });

  it("shows only the chosen station's passes", () => {
    const plana = { kind: "station", stationId: "plana" } as const;

    expect(filterShows(plana, "plana")).toBe(true);
    expect(filterShows(plana, "dubbo")).toBe(false);
    expect(filterShows(ALL_STATIONS, "dubbo")).toBe(true);
  });
});
