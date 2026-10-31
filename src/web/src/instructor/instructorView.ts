import type { ListedScenario } from "./instructorApi";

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
