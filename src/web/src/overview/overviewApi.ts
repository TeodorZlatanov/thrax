import type { MissionAddresses } from "../mission/missionAddresses";
import { isRecord } from "../telemetry/yamcsApi";

/** How far back the Spacecraft card counts safe mode entries. */
export const SAFE_MODE_WINDOW_MS = 30 * 86_400_000;

/** SAFE_SINCE's "never in safe mode": GPS time 0, which Housekeeping sends outside safe mode. */
const NEVER_SAFE = Date.parse("1980-01-06T00:00:00Z");

/**
 * Yamcs's value ranges of SAFE_SINCE over the 30 days to `nowMs`, whole minutes so the address
 * changes once a minute, not every second. Each range is a run of one value, so the archive's
 * months of samples come back as a handful of ranges.
 */
export function safeSinceRangesUrl(addresses: MissionAddresses, nowMs: number): string {
  const stop = Math.floor(nowMs / 60_000) * 60_000;
  const start = new Date(stop - SAFE_MODE_WINDOW_MS).toISOString();
  return (
    `/yamcs/api/archive/${addresses.yamcsInstance}/parameters/BALKAN2/SAFE_SINCE/ranges` +
    `?start=${encodeURIComponent(start)}&stop=${encodeURIComponent(new Date(stop).toISOString())}`
  );
}

/**
 * Check Yamcs's ranges answer for SAFE_SINCE and return each safe mode entry's start, in ms since
 * the epoch, once each. Each entry stamps a new SAFE_SINCE, so the distinct values are the entries.
 */
export function parseSafeModeStarts(body: unknown): number[] {
  if (!isRecord(body) || Array.isArray(body)) throw new Error("Not a ranges answer");
  const ranges = body.range ?? [];
  if (!Array.isArray(ranges)) throw new Error("The ranges answer has no ranges");
  const starts = new Set<number>();
  for (const range of ranges) {
    if (!isRecord(range) || !Array.isArray(range.engValues)) {
      throw new Error("A range has no values");
    }
    for (const value of range.engValues) {
      if (!isRecord(value) || value.type !== "TIMESTAMP") {
        throw new Error("A SAFE_SINCE value isn't a time");
      }
      const at = Date.parse(String(value.stringValue));
      if (Number.isNaN(at)) throw new Error("A SAFE_SINCE value has no time");
      if (at !== NEVER_SAFE) starts.add(at);
    }
  }
  return [...starts].sort((a, b) => a - b);
}

/** The safe mode entries that began in the 30 days to `nowMs`. */
export function safeModeEntries(starts: readonly number[], nowMs: number): number {
  return starts.filter((start) => start > nowMs - SAFE_MODE_WINDOW_MS && start <= nowMs).length;
}
