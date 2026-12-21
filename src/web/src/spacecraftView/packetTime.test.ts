import { expect, it } from "vitest";

import { hearPacket, offsetFrom, sampledAt } from "./packetTime";

const NOON = Date.parse("2026-12-21T12:00:00Z");
const live = (packetMs: number) => ({ packetMs, receiving: true });
const FAST = { offsetS: 52, measuredAtMs: NOON - 60_000 };

it("times a packet by when it came, once one has come while the view is open", () => {
  const first = hearPacket(null, live(NOON + 52_000), NOON);
  const same = hearPacket(first, live(NOON + 52_000), NOON + 400);
  const next = hearPacket(same, live(NOON + 53_000), NOON + 1100);

  // The first may have been waiting for hours, so only the measured offset can time it.
  expect(sampledAt(first, FAST, NOON + 400)).toBe(NOON);
  expect(same).toBe(first);
  expect(sampledAt(next, FAST, NOON + 1900)).toBe(NOON + 1100);
});

it("knows a clock that was just set back, before the archive does", () => {
  const before = hearPacket(
    hearPacket(null, live(NOON + 52_000), NOON),
    live(NOON + 53_000),
    NOON + 1000,
  );
  const set = hearPacket(before, live(NOON + 2000), NOON + 2000);

  expect(sampledAt(set, FAST, NOON + 2500)).toBe(NOON + 2000);
  expect(offsetFrom(set, FAST)?.offsetS).toBe(0);
  expect(offsetFrom(before, FAST)?.offsetS).toBe(52);
});

it("never takes a packet for one from the future, and falls back on what was measured", () => {
  const first = hearPacket(null, live(NOON + 52_000), NOON);

  expect(sampledAt(first, null, NOON)).toBe(NOON);
  expect(offsetFrom(first, FAST)).toBe(FAST);
  expect(offsetFrom(null, FAST)).toBe(FAST);
});

it("doesn't take the last values, read a part at a time between Passes, for a packet just come", () => {
  const old = (packetMs: number) => ({ packetMs, receiving: false });
  const first = hearPacket(null, old(NOON - 3_600_000), NOON);
  const newer = hearPacket(first, old(NOON - 1_800_000), NOON + 500);

  expect(offsetFrom(newer, FAST)).toBe(FAST);
  expect(sampledAt(newer, FAST, NOON + 500)).toBe(NOON - 1_800_000 - 52_000);
});
