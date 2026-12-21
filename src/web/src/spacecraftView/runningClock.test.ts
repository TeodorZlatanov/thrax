import { expect, it } from "vitest";

import { clockAt, readClock } from "./runningClock";

const START = { readMs: 1_000_000, wallMs: 500, speed: 1 };

it("runs on between readings at the speed in force", () => {
  expect(clockAt(START, 750)).toBe(1_000_250);
  expect(clockAt({ ...START, speed: 60 }, 1500)).toBe(1_060_000);
  expect(clockAt({ ...START, speed: 0 }, 9000)).toBe(1_000_000);
});

it("never goes back for a reading that came a little late, and follows a real jump", () => {
  const late = { readMs: 1_000_900, wallMs: 1500, speed: 1 };
  const ahead = { readMs: 1_001_100, wallMs: 1500, speed: 1 };
  const jumped = { readMs: 2_000, wallMs: 1500, speed: 1 };

  expect(readClock(null, START)).toBe(START);
  expect(readClock(START, late)).toBe(START);
  expect(readClock(START, ahead)).toBe(ahead);
  expect(readClock(START, jumped)).toBe(jumped);
});

it("takes a new speed at once", () => {
  const paused = { readMs: 1_000_900, wallMs: 1500, speed: 0 };

  expect(readClock(START, paused)).toBe(paused);
});
