const TIME_TEXT = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\s*(?:UTC|Z))?$/i;

/**
 * The time a field names as "2026-10-29 18:00:00", in ms since the epoch; null when it isn't one.
 * A trailing "UTC" or "Z" is allowed, and an impossible date such as 2026-02-30 is refused.
 */
export function parseTimeText(text: string): number | null {
  const match = TIME_TEXT.exec(text.trim());
  if (!match) return null;
  const [year, month, day, hour, minute, second] = match.slice(1).map(Number);
  const ms = Date.UTC(year, month - 1, day, hour, minute, second);
  const back = new Date(ms);
  // Date.UTC rolls 2026-02-30 over into March; a real date comes back unchanged.
  if (back.getUTCMonth() !== month - 1 || back.getUTCDate() !== day || hour > 23) return null;
  if (minute > 59 || second > 59) return null;
  return ms;
}
