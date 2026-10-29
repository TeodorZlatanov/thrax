/** The notice that a Pass started with Commands held: which station, and how many wait. */
export type AosNotice = { stationId: string; count: number };

/**
 * The notice after one more look at the uplink station and the queue. It opens when an uplink
 * station comes into contact, after none, with Commands held; it follows the count while open,
 * and closes when the queue empties. `held` is null while the queue's length is unknown.
 */
export function nextAosNotice(
  current: AosNotice | null,
  previousUplink: string | null,
  uplink: string | null,
  held: number | null,
): AosNotice | null {
  if (held === 0) return null;
  if (current) return held === null ? current : { ...current, count: held };
  if (previousUplink === null && uplink !== null && held !== null) {
    return { stationId: uplink, count: held };
  }
  return null;
}

/** The notice's words: "Pass started · PLANA · 3 Commands queued". */
export function aosNoticeText(notice: AosNotice, stationName: string): string {
  const commands = notice.count === 1 ? "1 Command" : `${notice.count} Commands`;
  return `Pass started · ${stationName.toUpperCase()} · ${commands} queued`;
}
