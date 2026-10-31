import type { ListedScenario, LiveValue, ScenarioRun } from "./instructorApi";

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
