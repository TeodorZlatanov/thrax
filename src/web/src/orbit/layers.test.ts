import { afterEach, describe, expect, it, vi } from "vitest";

import { ALL_LAYERS_ON, layersToDraw, readLayerSettings, saveLayerSettings } from "./layers";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("the layer settings", () => {
  it("are all on by default", () => {
    expect(readLayerSettings()).toEqual(ALL_LAYERS_ON);
  });

  it("remember a layer turned off", () => {
    saveLayerSettings({ ...ALL_LAYERS_ON, footprint: false });

    expect(readLayerSettings()).toEqual({ ...ALL_LAYERS_ON, footprint: false });
  });

  it("keep the stored choices from an older shape and turn new layers on", () => {
    localStorage.setItem("thrax.orbitTracking.layers", JSON.stringify({ footprint: false }));

    expect(readLayerSettings()).toEqual({ ...ALL_LAYERS_ON, footprint: false });
  });

  it("ignore stored values that aren't on or off", () => {
    localStorage.setItem(
      "thrax.orbitTracking.layers",
      JSON.stringify({ footprint: "no", graticule: false }),
    );

    expect(readLayerSettings()).toEqual({ ...ALL_LAYERS_ON, graticule: false });
  });

  it("fall back to all on when the stored value isn't JSON", () => {
    localStorage.setItem("thrax.orbitTracking.layers", "{not json");

    expect(readLayerSettings()).toEqual(ALL_LAYERS_ON);
  });

  it("fall back to all on when storage can't be read", () => {
    saveLayerSettings({ ...ALL_LAYERS_ON, footprint: false });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });

    expect(readLayerSettings()).toEqual(ALL_LAYERS_ON);
  });

  it("don't throw when storage can't be written", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });

    expect(() => saveLayerSettings(ALL_LAYERS_ON)).not.toThrow();
  });
});

describe("layersToDraw", () => {
  it("draws what is switched on", () => {
    expect(layersToDraw({ ...ALL_LAYERS_ON, orbitPath: false })).toEqual({
      ...ALL_LAYERS_ON,
      orbitPath: false,
    });
  });

  it("draws no station names when the stations themselves are off", () => {
    const drawn = layersToDraw({ ...ALL_LAYERS_ON, groundStations: false });

    expect(drawn.groundStations).toBe(false);
    expect(drawn.stationNames).toBe(false);
  });

  it("draws country names with the borders off", () => {
    const drawn = layersToDraw({ ...ALL_LAYERS_ON, countryBorders: false });

    expect(drawn.countryBorders).toBe(false);
    expect(drawn.countryNames).toBe(true);
  });
});
