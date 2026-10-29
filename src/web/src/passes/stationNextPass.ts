import type { PassesAnswer } from "./passesApi";
import { greyedReason, type GreyingContext, usablePasses } from "./passGreying";
import {
  formatCountdown,
  formatLaterAos,
  formatPassTime,
  nextPass,
  passesInProgress,
} from "./passTimes";

/**
 * The "Next pass" line on a station's card, for the Sim Clock time `nowMs`. Greyed passes don't
 * count, and the first pass after the 24 hours is named only when it is usable.
 */
export function stationNextPassLine(
  answer: PassesAnswer | null,
  stationId: string,
  nowMs: number,
  greying: GreyingContext,
): string {
  if (answer === null || answer.kind === "computing") return "Predicting passes";
  if (answer.kind === "no_orbit_data") return "No orbit data yet";
  const isStation = (id: string) => id === stationId;
  const usable = usablePasses(answer.passes, greying);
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
  const greyedSoon = answer.passes.some(
    (pass) => isStation(pass.station_id) && Date.parse(pass.los) > nowMs,
  );
  const none = greyedSoon ? "None usable in the next 24 hours" : "None in the next 24 hours";
  const later = answer.after_24_hours.find((entry) => entry.station_id === stationId)?.next_pass;
  if (!later) return greyedSoon ? none : "None in the next 7 days";
  return greyedReason(later, greying) === null ? `${none}. Next: ${formatLaterAos(later)}` : none;
}
