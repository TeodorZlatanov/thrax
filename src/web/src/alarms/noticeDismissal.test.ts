import { beforeEach, describe, expect, it } from "vitest";

import type { Alarm } from "./alarmsApi";
import { noticeClosed, readNoticeClosedThrough, saveNoticeClosedThrough } from "./noticeDismissal";

const ALARM: Alarm = {
  processor: "realtime",
  kind: "event",
  name: "/yamcs/event/ops/command-failed-41",
  seqNum: 12,
  level: "WARN",
  triggeredAt: "2026-10-30T14:15:49.000Z",
  receivedAt: "2026-10-30T14:15:49.000Z",
  value: "Command failed: TX_OFF · TIMED OUT",
  limit: null,
  outOfLimits: true,
  acknowledged: false,
  shelvedUntil: null,
};

describe("closing the alarm notice", () => {
  it("shows the notice until it is closed", () => {
    expect(noticeClosed(ALARM, null)).toBe(false);
  });

  it("keeps it closed for the alarm it showed and every older one", () => {
    const closedThrough = Date.parse(ALARM.receivedAt);
    const older = { ...ALARM, receivedAt: "2026-10-30T14:15:48.000Z" };

    expect(noticeClosed(ALARM, closedThrough)).toBe(true);
    expect(noticeClosed(older, closedThrough)).toBe(true);
  });

  it("brings it back for an alarm received after", () => {
    const newer = { ...ALARM, receivedAt: "2026-10-30T14:20:00.000Z" };

    expect(noticeClosed(newer, Date.parse(ALARM.receivedAt))).toBe(false);
  });

  describe("after a reload", () => {
    beforeEach(() => localStorage.clear());

    it("remembers it for its own mission alone, as each has its own clock", () => {
      const december = Date.parse("2026-12-13T19:00:00.000Z");
      saveNoticeClosedThrough("live", december);

      expect(readNoticeClosedThrough("live")).toBe(december);
      expect(readNoticeClosedThrough("45")).toBeNull();
    });
  });
});
