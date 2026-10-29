import { describe, expect, it } from "vitest";

import { aosNoticeText, nextAosNotice } from "./aosNotice";

describe("the AOS notice for held Commands", () => {
  it("opens when an uplink station comes into contact with Commands held", () => {
    expect(nextAosNotice(null, null, "plana", 3)).toEqual({ stationId: "plana", count: 3 });
  });

  it("doesn't open with nothing held, or for a station already in contact", () => {
    expect(nextAosNotice(null, null, "plana", 0)).toBeNull();
    expect(nextAosNotice(null, "plana", "plana", 3)).toBeNull();
    expect(nextAosNotice(null, null, "plana", null)).toBeNull();
  });

  it("stays open through the pass and after it, following the count, until the queue empties", () => {
    const open = { stationId: "plana", count: 3 };

    expect(nextAosNotice(open, "plana", null, 3)).toEqual(open);
    expect(nextAosNotice(open, "plana", "plana", 2)).toEqual({ stationId: "plana", count: 2 });
    expect(nextAosNotice(open, "plana", "plana", null)).toEqual(open);
    expect(nextAosNotice(open, "plana", "plana", 0)).toBeNull();
  });

  it("says where and how many", () => {
    expect(aosNoticeText({ stationId: "plana", count: 3 }, "Plana")).toBe(
      "Pass started · PLANA · 3 Commands queued",
    );
    expect(aosNoticeText({ stationId: "plana", count: 1 }, "Plana")).toBe(
      "Pass started · PLANA · 1 Command queued",
    );
  });
});
