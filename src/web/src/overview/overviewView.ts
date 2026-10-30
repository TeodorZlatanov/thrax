import type { CurrentElementSet, GroundStation, NoOrbitData } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { type GreyingContext, usablePasses } from "../passes/passGreying";
import { formatCountdown, formatPassTime, nextPass, passesInProgress } from "../passes/passTimes";

/** The line under the screen's title, with the orbit's figures once an element set is in use. */
export function overviewSubtitle(elementSet: CurrentElementSet | NoOrbitData | null): string {
  if (elementSet?.kind !== "element_set") return "BALKAN-2-SIM";
  const altitude = Math.round(elementSet.mean_altitude_km);
  return `BALKAN-2-SIM · LEO ${altitude} km · Sun-synchronous ${elementSet.inclination_deg.toFixed(1)}°`;
}

/** The Next Pass card: a Pass in progress, the next AOS, or why there is neither. */
export type NextPassView =
  | {
      kind: "in-progress";
      /** The station's name in capitals, with "+1" when another station is in contact too. */
      station: string;
      countdown: string;
      line: string;
    }
  | { kind: "next"; station: string; countdown: string; line: string }
  | { kind: "message"; text: string };

function upperName(stations: readonly GroundStation[], stationId: string): string {
  return (stations.find((station) => station.id === stationId)?.name ?? stationId).toUpperCase();
}

/**
 * The Next Pass card at `nowMs`, as the pass status pill decides it: every station, greyed
 * passes skipped. `stale` is Flight Dynamics not answering.
 */
export function nextPassView(
  answer: PassesAnswer | null,
  stale: boolean,
  nowMs: number,
  stations: readonly GroundStation[],
  greying: GreyingContext,
): NextPassView {
  if (stale) return { kind: "message", text: "Flight Dynamics isn't responding. Retrying." };
  if (greying.emulatorLost) {
    return { kind: "message", text: "Stations offline. The emulator isn't responding." };
  }
  if (answer === null || answer.kind === "computing") {
    return { kind: "message", text: "Predicting passes" };
  }
  if (answer.kind === "no_orbit_data") return { kind: "message", text: "No orbit data yet" };
  const usable = usablePasses(answer.passes, greying);
  const current = passesInProgress(usable, nowMs);
  if (current.length > 0) {
    const [first] = current;
    const others = current.length > 1 ? ` +${current.length - 1}` : "";
    return {
      kind: "in-progress",
      station: `${upperName(stations, first.station_id)}${others}`,
      countdown: formatCountdown(Date.parse(first.los) - nowMs),
      line: `Pass in progress · LOS ${formatPassTime(first.los, nowMs)} UTC`,
    };
  }
  const next = nextPass(usable, nowMs);
  if (next === null) return { kind: "message", text: "No passes in the next 24 hours" };
  return {
    kind: "next",
    station: upperName(stations, next.station_id),
    countdown: formatCountdown(Date.parse(next.aos) - nowMs),
    line: `AOS ${formatPassTime(next.aos, nowMs)} UTC`,
  };
}

/** One row of a card's key-value list. */
export type OverviewRow = { label: string; value: string };

/** The Orbit card: the element set's mean orbit and how old it is, or why there is none. */
export type OrbitView =
  | {
      kind: "orbit";
      age: string;
      /** The element set's staleness, as the orbit data badge colours it. */
      ageTone: CurrentElementSet["staleness"];
      rows: OverviewRow[];
    }
  | { kind: "loading" }
  | { kind: "message"; text: string };

/** An element set's age: "18 h old", or "2.3 days old" from two days. */
function formatAge(hours: number): string {
  return hours < 48 ? `${Math.round(hours)} h old` : `${(hours / 24).toFixed(1)} days old`;
}

/** The Orbit card from Flight Dynamics' element set answer; null before the first answer. */
export function orbitView(elementSet: CurrentElementSet | NoOrbitData | null): OrbitView {
  if (elementSet === null) return { kind: "loading" };
  if (elementSet.kind === "no_orbit_data") return { kind: "message", text: "No orbit data yet" };
  return {
    kind: "orbit",
    age: `Element set ${formatAge(elementSet.age_hours)}`,
    ageTone: elementSet.staleness,
    rows: [
      { label: "Altitude", value: `${elementSet.mean_altitude_km.toFixed(1)} km` },
      { label: "Inclination", value: `${elementSet.inclination_deg.toFixed(2)}°` },
      { label: "Period", value: `${elementSet.period_min.toFixed(2)} min` },
      { label: "Eccentricity", value: elementSet.eccentricity.toFixed(5) },
      { label: "RAAN", value: `${elementSet.raan_deg.toFixed(2)}°` },
    ],
  };
}
