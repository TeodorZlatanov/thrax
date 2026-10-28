/** How far the look-ahead slider reaches: 24 hours, in minutes. */
export const LOOK_AHEAD_MAX_MINUTES = 24 * 60;

/** Read a look-ahead as the slider and banner show it: "Now", "+45 min", "+3 h 20 min". */
export function formatLookAhead(minutes: number): string {
  if (minutes === 0) return "Now";
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `+${rest} min`;
  return rest === 0 ? `+${hours} h` : `+${hours} h ${rest} min`;
}
