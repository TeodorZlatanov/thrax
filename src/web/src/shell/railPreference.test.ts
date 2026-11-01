import { afterEach, describe, expect, it, vi } from "vitest";

import { readRailExpanded, saveRailExpanded } from "./railPreference";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("the rail preference", () => {
  it("is collapsed by default", () => {
    expect(readRailExpanded()).toBe(false);
  });

  it("remembers that the rail was expanded", () => {
    saveRailExpanded(true);

    expect(readRailExpanded()).toBe(true);
  });

  it("falls back to collapsed when storage can't be read", () => {
    saveRailExpanded(true);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });

    expect(readRailExpanded()).toBe(false);
  });

  it("doesn't throw when storage can't be written", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });

    expect(() => saveRailExpanded(true)).not.toThrow();
  });
});
