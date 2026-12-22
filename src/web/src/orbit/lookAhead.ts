/** The furthest ahead Flight Dynamics predicts a position: 24 hours, in seconds. */
const LOOK_AHEAD_MAX_S = 24 * 60 * 60;

/** Read a look-ahead as the orbit card shows it: "+45 min", "+3 h 20 min". */
export function formatLookAhead(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `+${rest} min`;
  return rest === 0 ? `+${hours} h` : `+${hours} h ${rest} min`;
}

/**
 * How many whole seconds after `nowMs` the globe must show to be at `utc`; null when that moment
 * is past, or further ahead than Flight Dynamics predicts.
 */
export function lookAheadTo(utc: string, nowMs: number): number | null {
  const seconds = Math.round((Date.parse(utc) - nowMs) / 1000);
  return seconds > 0 && seconds <= LOOK_AHEAD_MAX_S ? seconds : null;
}
