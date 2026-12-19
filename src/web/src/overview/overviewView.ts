import type { CurrentElementSet, GroundStation, NoOrbitData } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { type GreyingContext, usablePasses } from "../passes/passGreying";
import {
  formatCountdown,
  formatDuration,
  formatPassTime,
  nextPass,
  passesInProgress,
} from "../passes/passTimes";
import { type MarginState, marginState } from "../stations/groundStationsView";
import type { LoggedPass } from "../stations/passLogApi";
import { FULL_LINK_MARGIN_DB } from "../subsystems/subsystemsView";
import { formatOffset, type OnboardOffset } from "../telemetry/onboardTime";
import { adcsModeTone, STORE_SAMPLE_S, storeFill } from "../telemetry/telemetryView";
import type { TelemetrySnapshot } from "../telemetry/yamcsApi";

const EARTH_RADIUS_KM = 6378.137;
/** The Earth's oblateness turns an orbit's plane by this × a^-3.5 × cos i, in degrees a day. */
const PLANE_TURN = -2.06474e14;
/** The Sun's mean motion round the sky: an orbit whose plane keeps up with it is Sun-synchronous. */
const SUN_DEG_PER_DAY = 0.9856;
const KEEPS_UP_WITHIN_DEG_PER_DAY = 0.05;

/** Whether the orbit's plane keeps its angle to the Sun, as a near-circular one's does. */
export function isSunSynchronous(altitudeKm: number, inclinationDeg: number): boolean {
  const turn =
    PLANE_TURN *
    (EARTH_RADIUS_KM + altitudeKm) ** -3.5 *
    Math.cos((inclinationDeg * Math.PI) / 180);
  return Math.abs(turn - SUN_DEG_PER_DAY) < KEEPS_UP_WITHIN_DEG_PER_DAY;
}

/** The line under the screen's title, with the orbit's figures once an element set is in use. */
export function overviewSubtitle(
  elementSet: CurrentElementSet | NoOrbitData | null,
  name: string,
): string {
  if (elementSet?.kind !== "element_set") return name;
  const altitude = Math.round(elementSet.mean_altitude_km);
  const kind = isSunSynchronous(elementSet.mean_altitude_km, elementSet.inclination_deg)
    ? "Sun-synchronous"
    : "Inclination";
  return `${name} · LEO ${altitude} km · ${kind} ${elementSet.inclination_deg.toFixed(1)}°`;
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

/** Below this, either way, the battery current reads as neither charging nor discharging. */
export const IDLE_CURRENT_A = 0.01;

function numberOf(snapshot: TelemetrySnapshot, name: string): number | null {
  const value = snapshot[name]?.value;
  return typeof value === "number" ? value : null;
}

function textOf(snapshot: TelemetrySnapshot, name: string): string | null {
  const value = snapshot[name]?.value;
  return value === undefined ? null : String(value);
}

/** The Spacecraft card: the Mode, the ADCS mode, and the safe mode entries seen in 30 days. */
export type SpacecraftView = {
  mode: string | null;
  modeTone: "nominal" | "warning";
  adcsMode: string | null;
  adcsTone: "warning" | "info";
  /** Null until the archive has answered. */
  safeModeEntries: number | null;
};

/** The Spacecraft card from the newest values and the count of safe mode entries. */
export function spacecraftView(
  snapshot: TelemetrySnapshot,
  safeModeEntries: number | null,
): SpacecraftView {
  const mode = textOf(snapshot, "OBC_MODE");
  const adcsMode = textOf(snapshot, "ADCS_MODE");
  return {
    mode,
    modeTone: mode === "SAFE" ? "warning" : "nominal",
    adcsMode,
    adcsTone: adcsModeTone(adcsMode ?? ""),
    safeModeEntries,
  };
}

/** The Battery card: the State of charge, and which way the current flows. */
export type BatteryView = {
  /** Whole percent, or null before any value. */
  stateOfCharge: number | null;
  flow: "CHARGING" | "DISCHARGING" | null;
};

/** The Battery card from BAT_SOC and BAT_I; positive current is charging. */
export function batteryView(snapshot: TelemetrySnapshot): BatteryView {
  const charge = numberOf(snapshot, "BAT_SOC");
  const current = numberOf(snapshot, "BAT_I");
  let flow: BatteryView["flow"] = null;
  if (current !== null && current > IDLE_CURRENT_A) flow = "CHARGING";
  if (current !== null && current < -IDLE_CURRENT_A) flow = "DISCHARGING";
  return { stateOfCharge: charge === null ? null : Math.round(charge), flow };
}

/** The Onboard card: the Onboard store's fill and the onboard time offset. */
export type OnboardView = {
  /** Whole percent, or null before any value. */
  storeFill: number | null;
  line: string;
};

/** The Onboard card from STORE_COUNT and the offset measured from the newest packet. */
export function onboardView(
  snapshot: TelemetrySnapshot,
  offset: OnboardOffset | null,
): OnboardView {
  const count = numberOf(snapshot, "STORE_COUNT");
  const clock = offset === null ? "offset not measured" : `offset ${formatOffset(offset.offsetS)}`;
  if (count === null) return { storeFill: null, line: `Onboard store · ${clock}` };
  const days = (count * STORE_SAMPLE_S) / 86_400;
  return {
    storeFill: Math.round(storeFill(count).fraction * 100),
    line: `${days.toFixed(1)} days stored · ${clock}`,
  };
}

/** One row of the last passes card. */
export type LastPassRow = {
  key: string;
  stationId: string;
  station: string;
  aos: string;
  duration: string;
  frames: string;
  margin: string;
  marginState: MarginState;
  /** The margin bar's fill, from 0 to 1. */
  marginFill: number;
  /** Cut short by the emulator stopping, so its LOS is the stop's. */
  cut: boolean;
};

/** The last passes card's rows, newest first, as the pass log gives them. */
export function lastPassRows(logged: readonly LoggedPass[], nowMs: number): LastPassRow[] {
  return logged.map((entry) => ({
    key: `${entry.station_id}-${entry.aos}`,
    stationId: entry.station_id,
    station: entry.station_name,
    aos: `${formatPassTime(entry.aos, nowMs)} UTC`,
    duration: formatDuration((Date.parse(entry.los) - Date.parse(entry.aos)) / 1000),
    frames: `${entry.frames_received.toLocaleString("en-GB")} · ${entry.frames_lost.toLocaleString("en-GB")} lost`,
    margin: `${entry.best_link_margin_db.toFixed(1)} dB`,
    marginState: marginState(entry.best_link_margin_db),
    marginFill: Math.min(Math.max(entry.best_link_margin_db / FULL_LINK_MARGIN_DB, 0), 1),
    cut: entry.cut,
  }));
}

/** What the last passes card says before any Pass is logged, naming the next one if it can. */
export function noPassesLoggedText(next: NextPassView): string {
  if (next.kind === "next")
    return `No passes logged yet. The next is ${next.station} in ${next.countdown}.`;
  if (next.kind === "in-progress") {
    return `No passes logged yet. One is in progress at ${next.station}, LOS in ${next.countdown}.`;
  }
  return "No passes logged yet.";
}
