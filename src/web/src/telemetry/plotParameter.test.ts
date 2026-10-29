import { afterEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_PLOT_PARAMETER, readPlotParameter, savePlotParameter } from "./plotParameter";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("the plotted parameter", () => {
  it("is State of charge by default", () => {
    expect(readPlotParameter()).toBe(DEFAULT_PLOT_PARAMETER);
  });

  it("is remembered", () => {
    savePlotParameter("BAT_V");

    expect(readPlotParameter()).toBe("BAT_V");
  });

  it("falls back to State of charge for a name that isn't a parameter", () => {
    localStorage.setItem("thrax.telemetry.plotParameter", "NOT_A_PARAMETER");

    expect(readPlotParameter()).toBe(DEFAULT_PLOT_PARAMETER);
  });

  it("falls back to State of charge when storage is blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });

    expect(readPlotParameter()).toBe(DEFAULT_PLOT_PARAMETER);
  });
});
