import type { PassesAnswer } from "./passesApi";
import { usablePasses } from "./passGreying";
import {
  formatCountdown,
  formatLaterAos,
  formatPassTime,
  nextPass,
  passesInProgress,
} from "./passTimes";

/** The "Next pass" line on a station's card, for the Sim Clock time `nowMs`; greyed passes don't count. */
export function stationNextPassLine(
  answer: PassesAnswer | null,
  stationId: string,
  nowMs: number,
): string {
  if (answer === null || answer.kind === "computing") return "Predicting passes";
  if (answer.kind === "no_orbit_data") return "No orbit data yet";
  const isStation = (id: string) => id === stationId;
  const usable = usablePasses(answer.passes);
  const [current] = passesInProgress(usable, nowMs, isStation);
  if (current) {
    return `In progress · LOS in ${formatCountdown(Date.parse(current.los) - nowMs)}`;
  }
  const next = nextPass(usable, nowMs, isStation);
  if (next) {
    const aos = formatPassTime(next.aos, nowMs);
    const countdown = formatCountdown(Date.parse(next.aos) - nowMs);
    return `${aos} UTC · max ${next.max_elevation_deg.toFixed(1)}° · in ${countdown}`;
  }
  const later = answer.after_24_hours.find((entry) => entry.station_id === stationId)?.next_pass;
  return later
    ? `None in the next 24 hours. Next: ${formatLaterAos(later)}`
    : "None in the next 7 days";
}
