import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer, PassSummary } from "./passesApi";
import { type GreyingContext, usablePasses } from "./passGreying";
import { formatCountdown, nextPass, passesInProgress } from "./passTimes";

/** What the pass status pill shows: a tone for its icon and colour, a lead, and the details. */
export type PassStatus = {
  /** "alarm" shows the status dot in place of the icon. */
  tone: "nominal" | "idle" | "warning" | "alarm";
  lead: string;
  detail: string | null;
};

function upperName(stations: readonly GroundStation[], stationId: string): string {
  return (stations.find((station) => station.id === stationId)?.name ?? stationId).toUpperCase();
}

/**
 * The pill's status at `nowMs`. It covers every station, whatever the panel's filter, since it
 * answers "when is the next contact at all", and skips greyed passes, since nothing comes down
 * during them. With every station Offline it says so, since "Next pass" would be untrue.
 */
export function passStatus(
  answer: PassesAnswer | null,
  stale: boolean,
  nowMs: number,
  stations: readonly GroundStation[],
  greying: GreyingContext,
): PassStatus {
  if (greying.emulatorLost) return { tone: "alarm", lead: "Stations offline", detail: null };
  if (stale) return { tone: "warning", lead: "Predictions paused", detail: null };
  if (answer === null || answer.kind === "computing") {
    return { tone: "idle", lead: "Predicting passes", detail: null };
  }
  if (answer.kind === "no_orbit_data") {
    return { tone: "idle", lead: "No orbit data yet", detail: null };
  }
  const usable = usablePasses(answer.passes, greying);
  const current = passesInProgress(usable, nowMs);
  if (current.length > 0) {
    const [first] = current;
    const others = current.length > 1 ? ` +${current.length - 1}` : "";
    const countdown = formatCountdown(Date.parse(first.los) - nowMs);
    return {
      tone: "nominal",
      lead: "Pass in progress",
      detail: `${upperName(stations, first.station_id)}${others} · LOS in ${countdown}`,
    };
  }
  const next = nextPass(usable, nowMs);
  if (next) {
    const countdown = formatCountdown(Date.parse(next.aos) - nowMs);
    return {
      tone: "idle",
      lead: "Next pass",
      detail: `${upperName(stations, next.station_id)} in ${countdown}`,
    };
  }
  return { tone: "idle", lead: "No passes in the next 24 hours", detail: null };
}

/** A notice that a pass started or ended. */
export type PassNotice = { id: string; kind: "started" | "ended" | "prime"; text: string };

/**
 * The notices for AOS and LOS times crossed between two Sim Clock readings, in time order.
 * Opening the page has no earlier reading, so a pass already in progress gives no notice. A greyed
 * pass gives none either: no contact starts or ends.
 */
export function crossedPassEvents(
  passes: readonly PassSummary[],
  fromMs: number,
  toMs: number,
  stations: readonly GroundStation[],
  greying: GreyingContext,
): PassNotice[] {
  const crossed = (utc: string) => {
    const at = Date.parse(utc);
    return fromMs < at && at <= toMs;
  };
  const events: { at: number; notice: PassNotice }[] = [];
  for (const pass of usablePasses(passes, greying)) {
    const name = upperName(stations, pass.station_id);
    if (crossed(pass.aos)) {
      events.push({
        at: Date.parse(pass.aos),
        notice: { id: `${pass.id}-aos`, kind: "started", text: `Pass started · ${name}` },
      });
    }
    if (crossed(pass.los)) {
      events.push({
        at: Date.parse(pass.los),
        notice: { id: `${pass.id}-los`, kind: "ended", text: `Pass ended · ${name}` },
      });
    }
  }
  return events.sort((a, b) => a.at - b.at).map((event) => event.notice);
}
