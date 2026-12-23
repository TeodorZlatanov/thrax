import { askThrax } from "../session/askThrax";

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
    response = await askThrax(url, {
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

/** Start a run of `scenarioId` from its file's start or the Live Mission's state. */
export function startScenarioRun(scenarioId: string, start: "file" | "live"): Promise<ScenarioRun> {
  return send(RUNS_URL, { scenario_id: scenarioId, start });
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

/** What a run from the Live Mission's state would start from. */
export const LIVE_START_URL = `${RUNS_URL}/live-start`;

/** One value the run would start from, and when Yamcs received it; null if never. */
export type LiveValue = {
  parameter: string;
  value: number | string | null;
  received_at: string | null;
};

/** The Live Mission's state a run could start from, or why it can't. */
export type LiveStart = {
  epoch: string;
  element_set_epoch: string | null;
  values: LiveValue[];
  problem: string | null;
};

/** Check the Live Mission's start. */
export function parseLiveStart(body: unknown): LiveStart {
  if (
    !isRecord(body) ||
    !isText(body.epoch) ||
    !isTextOrNull(body.element_set_epoch) ||
    !isTextOrNull(body.problem) ||
    !Array.isArray(body.values) ||
    !body.values.every(
      (value) =>
        isRecord(value) &&
        isText(value.parameter) &&
        (value.value === null || isText(value.value) || typeof value.value === "number") &&
        isTextOrNull(value.received_at),
    )
  ) {
    throw new Error("Not a Live start");
  }
  return body as LiveStart;
}

/** A run's clock as the Instructor sets it. */
export type ClockSetting = { speed: 1 | 10 | 60; paused: boolean };

/** Pause, resume or change the run's speed; rejects with ops's reason. */
export async function setScenarioClock(setting: ClockSetting): Promise<void> {
  let response: Response;
  try {
    response = await askThrax(`${ACTIVE_RUN_URL}/clock`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(setting),
    });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  if (!response.ok) {
    const answer: unknown = await response.json().catch(() => null);
    const detail = (answer as { detail?: unknown } | null)?.detail;
    throw new Error(isText(detail) ? detail : "Couldn't reach the ops service. Try again.");
  }
}

/** The run's Faults, injected ones always, drawn ones once revealed. */
export const FAULTS_URL = `${ACTIVE_RUN_URL}/faults`;

/** One Fault and its settings, as the Simulator takes it. */
export type FaultSettings =
  | { kind: "battery_cell_degraded"; capacity_lost: number }
  | { kind: "array_string_lost"; output_lost: number }
  | { kind: "heater_stuck"; state: "ON" | "OFF" }
  | { kind: "transmitter_failed" }
  | { kind: "receiver_failed" }
  | { kind: "clock_jump"; minutes: number }
  | { kind: "station_outage"; station: string; hours: number }
  | { kind: "wheel_seized"; wheel: "X" | "Y" | "Z" };

/** One Fault of the run; times are on the Scenario clock. */
export type RunFault = {
  id: number;
  fault: FaultSettings;
  onset_at: string;
  source: "drawn" | "injected";
  cleared_at: string | null;
  known_in_advance: boolean;
};

function isFault(value: unknown): value is FaultSettings {
  if (!isRecord(value)) return false;
  switch (value.kind) {
    case "battery_cell_degraded":
      return typeof value.capacity_lost === "number";
    case "array_string_lost":
      return typeof value.output_lost === "number";
    case "heater_stuck":
      return value.state === "ON" || value.state === "OFF";
    case "transmitter_failed":
    case "receiver_failed":
      return true;
    case "clock_jump":
      return typeof value.minutes === "number";
    case "station_outage":
      return typeof value.station === "string" && typeof value.hours === "number";
    case "wheel_seized":
      return value.wheel === "X" || value.wheel === "Y" || value.wheel === "Z";
    default:
      return false;
  }
}

function isRunFault(value: unknown): value is RunFault {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    isFault(value.fault) &&
    isText(value.onset_at) &&
    (value.source === "drawn" || value.source === "injected") &&
    isTextOrNull(value.cleared_at) &&
    typeof value.known_in_advance === "boolean"
  );
}

/** The run's Faults as S13 may see them: the drawn ones only once revealed. */
export type RunFaults = { revealed: boolean; faults: RunFault[] };

/** Check the run's Faults. */
export function parseFaults(body: unknown): RunFaults {
  if (
    !isRecord(body) ||
    typeof body.revealed !== "boolean" ||
    !Array.isArray(body.faults) ||
    !body.faults.every(isRunFault)
  ) {
    throw new Error("Not Faults");
  }
  return { revealed: body.revealed, faults: body.faults };
}

async function sendFault(url: string, body: object | null): Promise<RunFault> {
  let response: Response;
  try {
    response = await askThrax(url, {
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
  if (!isRunFault(answer)) throw new Error("Not a Fault");
  return answer;
}

/** Bring a Fault into the run now. */
export function injectFault(fault: FaultSettings): Promise<RunFault> {
  return sendFault(FAULTS_URL, { fault });
}

/** End an injected Fault now. */
export function clearFault(faultId: number): Promise<RunFault> {
  return sendFault(`${FAULTS_URL}/${faultId}/clear`, null);
}

/** Reveal the run's drawn Faults; the Reveal is recorded in the debrief. */
export async function revealFaults(): Promise<RunFaults> {
  let response: Response;
  try {
    response = await askThrax(`${ACTIVE_RUN_URL}/reveal`, { method: "POST" });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (answer as { detail?: unknown } | null)?.detail;
    throw new Error(isText(detail) ? detail : "Couldn't reach the ops service. Try again.");
  }
  return parseFaults(answer);
}
