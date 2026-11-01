import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { formatCountdown, formatPassTime } from "../passes/passTimes";
import type { Contact, NoSband } from "../telemetry/contactApi";
import type { FileDownlink } from "./payloadApi";

/** The next S-band Pass: its station, its AOS and the countdown, or that one is going on. */
export type NextSbandPass = { station: string; aos: string; countdown: string; now: boolean };

/** The first S-band Pass still to end, from the predictions; null with none in 24 hours. */
export function nextSbandPass(
  answer: PassesAnswer | null,
  stations: readonly GroundStation[],
  nowMs: number,
): NextSbandPass | null {
  if (answer?.kind !== "passes") return null;
  const next = answer.passes.find((pass) => pass.sband && Date.parse(pass.los) > nowMs);
  if (!next) return null;
  const name = stations.find((station) => station.id === next.station_id)?.name ?? next.station_id;
  const aosMs = Date.parse(next.aos);
  return {
    station: name.toUpperCase(),
    aos: `${formatPassTime(next.aos, nowMs)} UTC`,
    countdown: aosMs > nowMs ? `in ${formatCountdown(aosMs - nowMs)}` : "now",
    now: aosMs <= nowMs,
  };
}

const NO_SBAND: Record<NoSband, string> = {
  "transmitter-off": "Transmitter off",
  "below-margin": "Below the link margin",
};

/**
 * Why no S-band comes down in the Pass going on now; null when it does, or when no station is
 * in contact. Only stations without S-band in contact: "Not an S-band station".
 */
export function noSbandNow(contact: Contact | null): string | null {
  const links = contact?.links ?? [];
  if (links.length === 0) return null;
  const sband = links.flatMap((link) => (link.sband ? [link.sband] : []));
  if (sband.length === 0) return "Not an S-band station";
  if (sband.some((link) => link.no_sband === null)) return null;
  const best = sband.reduce((a, b) => (b.link_margin_db > a.link_margin_db ? b : a));
  return best.no_sband === null ? null : NO_SBAND[best.no_sband];
}

/** The bytes of the File Downlinks completed on the UTC day of `nowMs`. */
export function downlinkedToday(downlinks: readonly FileDownlink[], nowMs: number): number {
  const today = new Date(nowMs).toISOString().slice(0, 10);
  return downlinks
    .filter((each) => each.state === "completed" && each.started_at.slice(0, 10) === today)
    .reduce((sum, each) => sum + each.bytes_total, 0);
}

/** How many File Downlinks are still going: waiting, sending or paused between Passes. */
export function inProgress(downlinks: readonly FileDownlink[]): number {
  return downlinks.filter((each) => ["queued", "sending", "paused"].includes(each.state)).length;
}
