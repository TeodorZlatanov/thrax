import { afterEach, describe, expect, it, vi } from "vitest";

import { readFollowPreference, saveFollowPreference } from "./followPreference";

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("the Follow preference", () => {
  it("is on by default", () => {
    expect(readFollowPreference()).toBe(true);
  });

  it("remembers that Follow was turned off", () => {
    saveFollowPreference(false);

    expect(readFollowPreference()).toBe(false);
  });

  it("falls back to on when storage can't be read", () => {
    saveFollowPreference(false);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });

    expect(readFollowPreference()).toBe(true);
  });

  it("doesn't throw when storage can't be written", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });

    expect(() => saveFollowPreference(false)).not.toThrow();
  });
});
