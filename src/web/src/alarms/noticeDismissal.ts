import type { Alarm } from "./alarmsApi";

/** Kept by mission: a Scenario's clock can be months behind the Live Mission's. */
function storageKey(mission: string): string {
  return `thrax.alarms.noticeClosedThrough.${mission}`;
}

/**
 * Whether the Operator closed the notice on `alarm` or a newer one. Closing covers every alarm
 * received up to then, so acknowledging one doesn't bring the notice back for an older one; only
 * an alarm received later does. `closedThroughMs` is the newest receipt time closing covered.
 */
export function noticeClosed(alarm: Alarm, closedThroughMs: number | null): boolean {
  return closedThroughMs !== null && Date.parse(alarm.receivedAt) <= closedThroughMs;
}

/** When the closed notice's alarm was received, saved on this browser; null if never closed. */
export function readNoticeClosedThrough(mission: string): number | null {
  try {
    const stored = Number(localStorage.getItem(storageKey(mission)));
    return Number.isFinite(stored) && stored > 0 ? stored : null;
  } catch {
    // Storage can be blocked; the notice shows then, as it would on a first visit.
    return null;
  }
}

/** Remember the close for the next visit; a storage failure only loses the memory. */
export function saveNoticeClosedThrough(mission: string, ms: number): void {
  try {
    localStorage.setItem(storageKey(mission), String(ms));
  } catch {
    // Not remembering is harmless; the notice stays closed for this visit.
  }
}
