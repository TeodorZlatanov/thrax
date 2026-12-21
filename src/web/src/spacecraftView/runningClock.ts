/** The Sim Clock between its readings: it runs on at the speed in force from the last one. */
export type RunningClock = { readMs: number; wallMs: number; speed: number };

/** A reading this far from where the clock had run to is a jump, such as another run's start. */
const JUMP_MS = 2000;

/** The clock's time at `wallMs`, the browser's own steady clock. */
export function clockAt({ readMs, wallMs, speed }: RunningClock, nowWallMs: number): number {
  return readMs + (nowWallMs - wallMs) * speed;
}

/**
 * The clock after a new reading. Readings arrive late by different amounts, so one a little behind
 * where the clock has run to is let pass rather than sending the picture backwards.
 */
export function readClock(before: RunningClock | null, reading: RunningClock): RunningClock {
  if (before === null || before.speed !== reading.speed) return reading;
  const behindMs = clockAt(before, reading.wallMs) - reading.readMs;
  return behindMs > 0 && behindMs < JUMP_MS * Math.max(1, reading.speed) ? before : reading;
}
