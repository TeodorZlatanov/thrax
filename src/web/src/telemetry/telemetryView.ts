import type { PassSummary } from "../passes/passesApi";
import { usablePasses } from "../passes/passGreying";
import { formatCountdown, nextPass } from "../passes/passTimes";
import { type Contact, primeStationName } from "./contactApi";
import type { TelemetrySnapshot, TelemetryValue } from "./yamcsApi";

/** How old the last packet may be during a pass before its time turns amber. */
export const LATE_AFTER_MS = 5000;

/** What the Telemetry screen shows, decided from Yamcs, the emulator and the Sim Clock. */
export type TelemetryView =
  | { kind: "loading" }
  | { kind: "unreachable" }
  | { kind: "no-telemetry"; nextAos: string | null }
  | {
      kind: "values";
      snapshot: TelemetrySnapshot;
      packetMs: number;
      receiving: boolean;
      late: boolean;
      paused: boolean;
      headline: string;
      /** In contact, but the newest packet says the transmitter is off: nothing comes down. */
      transmitterOff: boolean;
    };

/** The inputs to `telemetryView`, as the screen's polls hold them. */
export type TelemetryInputs = {
  snapshot: TelemetrySnapshot | null;
  yamcsLost: boolean;
  contact: Contact | null;
  contactLost: boolean;
  passes: readonly PassSummary[];
  stationNames: ReadonlyMap<string, string>;
  nowMs: number;
};

/** "PLANA in 1:23:45", or null with no usable Pass in sight. */
export function nextAosText({
  passes,
  stationNames,
  nowMs,
  contactLost,
}: Pick<TelemetryInputs, "passes" | "stationNames" | "nowMs" | "contactLost">): string | null {
  const next = nextPass(usablePasses(passes, { emulatorLost: contactLost }), nowMs);
  if (!next) return null;
  const name = (stationNames.get(next.station_id) ?? next.station_id).toUpperCase();
  return `${name} in ${formatCountdown(Date.parse(next.aos) - nowMs)}`;
}

/** A UTC time of day, "14:32:07 UTC". */
export function formatUtcTime(ms: number): string {
  return `${new Date(ms).toISOString().slice(11, 19)} UTC`;
}

/** Decide what the screen shows now. */
export function telemetryView(inputs: TelemetryInputs): TelemetryView {
  const { snapshot, yamcsLost, contact, contactLost, nowMs } = inputs;
  if (snapshot === null) return { kind: yamcsLost ? "unreachable" : "loading" };
  const values = Object.values(snapshot);
  if (values.length === 0) return { kind: "no-telemetry", nextAos: nextAosText(inputs) };

  const packetMs = Math.max(...values.map((value) => value.generationMs));
  const knownContact = contactLost ? null : contact;
  const via = knownContact ? primeStationName(knownContact) : null;
  const transmitterOff = via !== null && snapshot.TX_STATE?.value === "OFF";
  const receiving = via !== null && !yamcsLost && !transmitterOff;
  const interval = housekeepingInterval(snapshot);
  // A packet is late once its next one is LATE_AFTER_MS overdue, whatever the interval.
  const late = receiving && nowMs - packetMs >= LATE_AFTER_MS + (interval - 1) * 1000;

  let headline: string;
  if (transmitterOff) {
    headline = `In contact with ${via.toUpperCase()} · transmitter off, no telemetry.`;
  } else if (receiving) {
    const rate = interval === 1 ? "1 packet/s" : `1 packet/${interval} s`;
    headline = `Real-time · ${rate} · receiving via ${via.toUpperCase()}`;
  } else {
    const lastVia = knownContact?.last_frame?.station_name;
    const lastFrame = `Last frame ${formatUtcTime(packetMs)}${lastVia ? ` via ${lastVia.toUpperCase()}` : ""}`;
    const nextAos = nextAosText(inputs);
    headline = nextAos ? `${lastFrame} · next AOS ${nextAos}` : lastFrame;
  }
  return {
    kind: "values",
    snapshot,
    packetMs,
    receiving,
    late,
    paused: yamcsLost,
    headline,
    transmitterOff,
  };
}

/** Uptime as days, hours and minutes: "179 d 05 h 12 min". */
export function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86_400);
  const hours = Math.floor((seconds % 86_400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${days} d ${pad(hours)} h ${pad(minutes)} min`;
}

/** Samples the Onboard store holds when full: 7 days at one a minute. */
export const STORE_CAPACITY = 10_080;
/** Seconds between the Onboard store's samples. */
export const STORE_SAMPLE_S = 60;

/** How full the Onboard store is, as its row says it ("62% · 4.3 days") and its bar fills (0 to 1). */
export function storeFill(count: number): { text: string; fraction: number } {
  const fraction = Math.min(Math.max(count / STORE_CAPACITY, 0), 1);
  const days = (count * STORE_SAMPLE_S) / 86_400;
  return { text: `${Math.round(fraction * 100)}% · ${days.toFixed(1)} days`, fraction };
}

/** How far along its scale a gauge is filled, from 0 to 1. */
export function gaugeFill(value: number, min: number, max: number): number {
  return Math.min(Math.max((value - min) / (max - min), 0), 1);
}

/** A value with its unit as the latest values card shows it. */
export function formatValue(
  value: Pick<TelemetryValue, "value">,
  decimals: number,
  unit: string,
  name: string,
): string {
  if (typeof value.value === "string") return value.value;
  if (name === "OBC_UPTIME") return formatUptime(value.value);
  if (name === "STORE_COUNT") return storeFill(value.value).text;
  const number = value.value.toFixed(decimals);
  if (unit === "°") return `${number}°`;
  return unit ? `${number} ${unit}` : number;
}

/** The ADCS mode chip's colour: amber while DETUMBLE gives up pointing, blue while it points. */
export function adcsModeTone(mode: string): "warning" | "info" {
  return mode === "DETUMBLE" ? "warning" : "info";
}

/** The heater's setting chip: blue while the thermostat runs it, amber while it is held OFF. */
export function heaterModeTone(mode: string): "warning" | "info" {
  return mode === "OFF" ? "warning" : "info";
}

/** The heater's row: "On" or "Off", and its setting (AUTO or OFF) when a packet has said. */
export function heaterView(
  snapshot: TelemetrySnapshot,
): { state: string; mode: string | null } | null {
  const state = snapshot.HEATER_STATE?.value;
  if (typeof state !== "string") return null;
  const mode = snapshot.HEATER_MODE?.value;
  return {
    state: state === "ON" ? "On" : "Off",
    mode: typeof mode === "string" && mode !== "NONE" ? mode : null,
  };
}

/** Housekeeping's interval in seconds, from the newest packet; 1 s before it says. */
export function housekeepingInterval(snapshot: TelemetrySnapshot): number {
  const value = snapshot.HK_INTERVAL?.value;
  return typeof value === "number" && value >= 1 ? value : 1;
}

/** The Mode chip beside the title, and in safe mode the line that says why and since when. */
export type ModeView = { mode: "NOMINAL" } | { mode: "SAFE"; line: string };

const SAFE_REASONS: Record<string, string> = {
  LOW_CHARGE: "State of charge below 20%",
  WATCHDOG: "no valid Command for 48 h",
  COMMANDED: "commanded",
};

/** The Mode from the newest packet, or null before any packet has said. */
export function modeView(snapshot: TelemetrySnapshot | null): ModeView | null {
  const mode = snapshot?.OBC_MODE?.value;
  if (mode === "NOMINAL") return { mode };
  if (mode !== "SAFE") return null;
  const reason = SAFE_REASONS[String(snapshot?.SAFE_REASON?.value)];
  const since = Date.parse(String(snapshot?.SAFE_SINCE?.value));
  const start = Number.isNaN(since)
    ? "Safe mode"
    : `Safe mode since ${new Date(since).toISOString().slice(11, 16)} UTC`;
  return { mode, line: reason ? `${start} · ${reason}` : start };
}
