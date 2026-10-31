import type {
  FaultSettings,
  ListedScenario,
  LiveValue,
  RunFault,
  ScenarioRun,
} from "./instructorApi";

/** "2026-10-29 23:40 UTC", to the minute. */
export function minuteText(iso: string): string {
  return `${new Date(iso).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

/** A length in hours as S13 says it: "24 h", "1.5 h". */
function hoursText(hours: number): string {
  return `${Number.isInteger(hours) ? hours : hours.toFixed(1)} h`;
}

/** What S13 says about a Scenario under its title: its length, its Faults and its last run. */
export function scenarioLine(scenario: ListedScenario): string {
  const parts = [
    scenario.length_hours === null ? null : hoursText(scenario.length_hours),
    scenario.faults.length === 0 ? "No Faults" : scenario.faults.join(" · "),
    scenario.starts_at === null ? null : `Starts ${minuteText(scenario.starts_at)}`,
    scenario.last_run_ended_at === null
      ? "Not run yet"
      : `Last run ended ${minuteText(scenario.last_run_ended_at)}`,
  ];
  return parts.filter((part) => part !== null).join(" · ");
}

/** The time left of a run's planned length, at Scenario time `nowMs`: "23 h 12 min left". */
export function timeLeftText(run: ScenarioRun, nowMs: number): string {
  const endMs = Date.parse(run.clock_start) + run.scenario.length_hours * 3_600_000;
  const minutes = Math.max(0, Math.ceil((endMs - nowMs) / 60_000));
  const hours = Math.floor(minutes / 60);
  return hours > 0 ? `${hours} h ${minutes % 60} min left` : `${minutes} min left`;
}

/** The line S13 shows once a run has ended: "Quiet day v1 ended at 2026-10-30 23:40 Scenario time." */
export function endedLine(run: ScenarioRun): string | null {
  if (run.clock_end === null || run.ended_by === null) return null;
  const at = new Date(run.clock_end).toISOString().slice(0, 16).replace("T", " ");
  const why = {
    plan: "",
    instructor: "",
    restart: " The Scenario Simulator restarted, which lost the run.",
  }[run.ended_by];
  return `${run.scenario.title} v${run.scenario_version} ended at ${at} Scenario time.${why}`;
}

/** One Live value as the Start choice lists it: "BAT_SOC 78.5 · as received at 09:20 UTC". */
export function liveValueLine(value: LiveValue): string {
  if (value.received_at === null || value.value === null) {
    return `${value.parameter} · never received`;
  }
  const at = new Date(value.received_at).toISOString().slice(11, 16);
  return `${value.parameter} ${value.value} · as received at ${at} UTC`;
}

/** The Faults Inject Fault offers, in the order S13 lists them, each with its file default. */
export const FAULT_CHOICES: readonly { label: string; fault: FaultSettings }[] = [
  { label: "Reaction wheel X seized", fault: { kind: "wheel_seized", wheel: "X" } },
  { label: "Reaction wheel Y seized", fault: { kind: "wheel_seized", wheel: "Y" } },
  { label: "Reaction wheel Z seized", fault: { kind: "wheel_seized", wheel: "Z" } },
  { label: "Battery cell degraded", fault: { kind: "battery_cell_degraded", capacity_lost: 0.25 } },
  { label: "Array string lost", fault: { kind: "array_string_lost", output_lost: 1 / 3 } },
  { label: "Heater stuck ON", fault: { kind: "heater_stuck", state: "ON" } },
  { label: "Heater stuck OFF", fault: { kind: "heater_stuck", state: "OFF" } },
  { label: "Transmitter failed", fault: { kind: "transmitter_failed" } },
  { label: "Receiver failed", fault: { kind: "receiver_failed" } },
  { label: "Onboard clock jump", fault: { kind: "clock_jump", minutes: 10 } },
  { label: "Ground station outage", fault: { kind: "station_outage", station: "plana", hours: 6 } },
];

const percent = (fraction: number) => `${Math.round(fraction * 100)}%`;

/** A Fault in words: "Battery cell degraded · 25% of capacity lost". */
export function faultText(fault: FaultSettings): string {
  switch (fault.kind) {
    case "battery_cell_degraded":
      return `Battery cell degraded · ${percent(fault.capacity_lost)} of capacity lost`;
    case "array_string_lost":
      return `Array string lost · ${percent(fault.output_lost)} of output lost`;
    case "heater_stuck":
      return `Heater stuck ${fault.state}`;
    case "transmitter_failed":
      return "Transmitter failed";
    case "receiver_failed":
      return "Receiver failed";
    case "clock_jump":
      return `Onboard clock jump · ${fault.minutes > 0 ? "+" : "−"}${Math.abs(fault.minutes)} min`;
    case "station_outage":
      return `Ground station outage · ${fault.station.toUpperCase()} for ${fault.hours} h`;
    case "wheel_seized":
      return `Reaction wheel ${fault.wheel} seized`;
  }
}

/** When a Fault came in and, if it has, when it was cleared: "from 00:10:00 · cleared 00:15:00". */
export function faultTimes(fault: RunFault): string {
  const time = (iso: string) => new Date(iso).toISOString().slice(11, 19);
  const from = `from ${time(fault.onset_at)}`;
  return fault.cleared_at === null ? from : `${from} · cleared ${time(fault.cleared_at)}`;
}

/** A drawn Fault's onset as Reveal lists it: "2026-10-30 01:12:05", and whether it is yet to come. */
export function drawnOnset(fault: RunFault, nowMs: number): { at: string; yet: boolean } {
  return {
    at: new Date(fault.onset_at).toISOString().slice(0, 19).replace("T", " "),
    yet: Date.parse(fault.onset_at) > nowMs,
  };
}

/** A Fault's one number setting as Inject Fault asks for it, or null for a Fault without one. */
export type NumberSetting = { label: string; value: number; min: number; max: number };

/** The number setting `fault` takes, at its value; fractions are asked as percentages. */
export function numberSetting(fault: FaultSettings): NumberSetting | null {
  switch (fault.kind) {
    case "battery_cell_degraded":
      return {
        label: "Capacity lost, %",
        value: Math.round(fault.capacity_lost * 100),
        min: 0,
        max: 100,
      };
    case "array_string_lost":
      return {
        label: "Output lost, %",
        value: Math.round(fault.output_lost * 100),
        min: 0,
        max: 100,
      };
    case "clock_jump":
      return { label: "Jump, minutes", value: fault.minutes, min: -1440, max: 1440 };
    case "station_outage":
      return { label: "Hours offline", value: fault.hours, min: 0.1, max: 48 };
    default:
      return null;
  }
}

/** `fault` with its number setting set to `value`, as typed. */
export function withNumber(fault: FaultSettings, value: number): FaultSettings {
  switch (fault.kind) {
    case "battery_cell_degraded":
      return { ...fault, capacity_lost: value / 100 };
    case "array_string_lost":
      return { ...fault, output_lost: value / 100 };
    case "clock_jump":
      return { ...fault, minutes: Math.round(value) };
    case "station_outage":
      return { ...fault, hours: value };
    default:
      return fault;
  }
}
