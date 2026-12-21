import { type OnboardOffset, utcFromOnboard } from "../telemetry/onboardTime";

/** The newest packet, by its own time, and when it came; null for one that was there already. */
export type HeardPacket = { packetMs: number; cameAtMs: number | null };

/**
 * The newest packet after one more look at `simMs`; any other time than before is a new one. Only
 * in contact did it come just now: otherwise the last values are being read, a part at a time.
 */
export function hearPacket(
  before: HeardPacket | null,
  { packetMs, receiving }: { packetMs: number; receiving: boolean },
  simMs: number,
): HeardPacket {
  if (before?.packetMs === packetMs) return before;
  return { packetMs, cameAtMs: before !== null && receiving ? simMs : null };
}

/**
 * When a packet was sampled, by the Sim Clock. Housekeeping goes down in the second it is sampled,
 * so that is when it came; for one that was there already, its own time less the measured offset.
 */
export function sampledAt(
  { packetMs, cameAtMs }: HeardPacket,
  measured: OnboardOffset | null,
  simMs: number,
): number {
  return cameAtMs ?? Math.min(simMs, utcFromOnboard(packetMs, measured));
}

/**
 * The onboard clock's offset by the newest packet that came. The archive's own measure lags: after
 * the clock is set back, its newest packet by time is an old one until the clock catches up.
 */
export function offsetFrom(
  heard: HeardPacket | null,
  measured: OnboardOffset | null,
): OnboardOffset | null {
  if (heard === null || heard.cameAtMs === null) return measured;
  return { offsetS: (heard.packetMs - heard.cameAtMs) / 1000, measuredAtMs: heard.cameAtMs };
}
