import { faultText } from "../instructor/instructorView";
import type { DebriefFault, DebriefRun, EndedBy } from "./debriefsApi";

const ENDED: Record<EndedBy, string> = {
  plan: "Planned end",
  instructor: "Ended early",
  restart: "Lost to a restart",
};

/** "30 Oct 01:40 UTC", to the minute. */
export function dayMinute(iso: string): string {
  const at = new Date(iso);
  const day = at.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  return `${day} ${at.toISOString().slice(11, 16)} UTC`;
}

/** What S14's runs card says about a run, under its title. */
export function runLine(run: DebriefRun): string {
  const ran = `Ran ${dayMinute(run.started_at)}`;
  const span =
    run.clock_end === null
      ? `Scenario time from ${dayMinute(run.clock_start)}`
      : `Scenario time ${dayMinute(run.clock_start)} to ${dayMinute(run.clock_end)}`;
  const ended = run.ended_by === null ? "Still going" : ENDED[run.ended_by];
  return [ran, span, ended].join(" · ");
}

/** A Fault's line on the debrief: what it was, and when it came, or that it never did. */
export function faultLine(fault: DebriefFault): string {
  const when = fault.came ? `came ${dayMinute(fault.onset_at)}` : "The run ended before it";
  return `${faultText(fault.fault)} · ${when}`;
}

/** A measured time as S14's tiles show it: "0:42:10", or "Not reached". */
export function duration(seconds: number | null): string {
  if (seconds === null) return "Not reached";
  const whole = Math.round(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const rest = whole % 60;
  return `${hours}:${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`;
}

/** The Scenarios among the runs, by title, for S14's filter. */
export function scenarioChoices(runs: readonly DebriefRun[]): { id: string; title: string }[] {
  const seen = new Map<string, string>();
  for (const run of runs) if (!seen.has(run.scenario_id)) seen.set(run.scenario_id, run.title);
  return [...seen]
    .map(([id, title]) => ({ id, title }))
    .sort((a, b) => a.title.localeCompare(b.title));
}
