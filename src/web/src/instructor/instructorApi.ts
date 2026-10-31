/** The ops service's Scenarios and runs, which only S13 reads. */
export const SCENARIOS_URL = "/api/ops/scenarios";

/** One Scenario file as S13 lists it; `problem` says why it can't be run, if it can't. */
export type ListedScenario = {
  id: string;
  title: string;
  version: number | null;
  purpose: string | null;
  length_hours: number | null;
  /** Each Fault described without its draw. */
  faults: string[];
  /** Where its Scenario clock starts; null when the file can't be run. */
  starts_at: string | null;
  problem: string | null;
  last_run_ended_at: string | null;
};

const isText = (value: unknown): value is string => typeof value === "string";
const isTextOrNull = (value: unknown) => value === null || isText(value);
const isNumberOrNull = (value: unknown) => value === null || typeof value === "number";
const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function isListedScenario(value: unknown): value is ListedScenario {
  return (
    isRecord(value) &&
    isText(value.id) &&
    isText(value.title) &&
    isNumberOrNull(value.version) &&
    isTextOrNull(value.purpose) &&
    isNumberOrNull(value.length_hours) &&
    Array.isArray(value.faults) &&
    value.faults.every(isText) &&
    isTextOrNull(value.starts_at) &&
    isTextOrNull(value.problem) &&
    isTextOrNull(value.last_run_ended_at)
  );
}

/** Check the Scenario list. */
export function parseScenarios(body: unknown): ListedScenario[] {
  if (!Array.isArray(body) || !body.every(isListedScenario)) throw new Error("Not Scenarios");
  return body;
}

const RUNS_URL = "/api/ops/scenario-runs";
/** The run in progress, or null between runs. */
export const ACTIVE_RUN_URL = `${RUNS_URL}/active`;
/** The run that started last, ended or not. */
export const NEWEST_RUN_URL = `${RUNS_URL}/newest`;

/** How a run ended: its planned length passed, the Instructor ended it, or its Simulator restarted. */
export type EndedBy = "plan" | "instructor" | "restart";

/** One run; times are real UTC, except `clock_start` and `clock_end` on the Scenario clock. */
export type ScenarioRun = {
  id: number;
  scenario_id: string;
  scenario_version: number;
  scenario: { title: string; length_hours: number };
  started_from: "file" | "live";
  started_at: string;
  ended_at: string | null;
  clock_start: string;
  clock_end: string | null;
  ended_by: EndedBy | null;
};

function isRun(value: unknown): value is ScenarioRun {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    isText(value.scenario_id) &&
    typeof value.scenario_version === "number" &&
    isRecord(value.scenario) &&
    isText(value.scenario.title) &&
    typeof value.scenario.length_hours === "number" &&
    (value.started_from === "file" || value.started_from === "live") &&
    isText(value.started_at) &&
    isTextOrNull(value.ended_at) &&
    isText(value.clock_start) &&
    isTextOrNull(value.clock_end) &&
    (value.ended_by === null ||
      ["plan", "instructor", "restart"].includes(value.ended_by as string))
  );
}

/** Check an answer that is a run or null, wrapped so null is an answer too. */
export function parseRunOrNone(body: unknown): { run: ScenarioRun | null } {
  if (body !== null && !isRun(body)) throw new Error("Not a Scenario run");
  return { run: body };
}

async function send(url: string, body: object | null): Promise<ScenarioRun> {
  let response: Response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body === null ? null : JSON.stringify(body),
    });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (answer as { detail?: unknown } | null)?.detail;
    throw new Error(isText(detail) ? detail : "Couldn't reach the ops service. Try again.");
  }
  if (!isRun(answer)) throw new Error("Not a Scenario run");
  return answer;
}

/** Start a run of `scenarioId` from its file's start; rejects with ops's reason. */
export function startScenarioRun(scenarioId: string): Promise<ScenarioRun> {
  return send(RUNS_URL, { scenario_id: scenarioId });
}

/** End the run in progress. */
export function endScenarioRun(): Promise<ScenarioRun> {
  return send(`${ACTIVE_RUN_URL}/end`, null);
}

/** A run's Sim Clock as its Simulator answers; null when the Simulator is idle. */
export type ScenarioClockReading = {
  utc: string;
  day_of_year: number;
  speed: number;
  speed_in_force: number;
  paused: boolean;
  held: boolean;
};

/** Check the Scenario Simulator's clock, wrapped so idle is an answer too. */
export function parseScenarioClock(body: unknown): { clock: ScenarioClockReading | null } {
  if (isRecord(body) && body.mode === "idle") return { clock: null };
  if (
    isRecord(body) &&
    body.mode === "scenario" &&
    isText(body.utc) &&
    typeof body.day_of_year === "number" &&
    typeof body.speed === "number" &&
    typeof body.speed_in_force === "number" &&
    typeof body.paused === "boolean" &&
    typeof body.held === "boolean"
  ) {
    const { utc, day_of_year, speed, speed_in_force, paused, held } = body;
    return { clock: { utc, day_of_year, speed, speed_in_force, paused, held } };
  }
  throw new Error("Not a Scenario clock");
}
