import { type MissionAddresses, opsMissionUrl } from "../mission/missionAddresses";
import { isMadeBy, type MadeBy } from "../names/madeBy";
import { askThrax } from "../session/askThrax";

const PROCEDURES_PATH = "/api/ops/procedures";
const RUNS_PATH = "/api/ops/runs";

/** The Procedures, each with the mission's newest run of it. */
export function proceduresUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, PROCEDURES_PATH);
}

/** The mission's active run. */
export function activeRunUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, `${RUNS_PATH}/active`);
}

/** The past runs card's runs: the mission's newest 20. */
export function pastRunsUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, `${RUNS_PATH}?limit=20`);
}

/** One run's full record, or `part` of it, such as "/abort". */
export function runUrl(addresses: MissionAddresses, runId: number, part = ""): string {
  return opsMissionUrl(addresses, `${RUNS_PATH}/${runId}${part}`);
}

/** Text to read and do, then sign off. */
export type Instruction = { kind: "instruction"; text: string; note: string | null };

/** A Command sent from the step; an argument of null is filled in by the Operator. */
export type CommandStep = {
  kind: "command";
  name: string;
  args: Record<string, string | null>;
  note: string | null;
};

/** A parameter checked against `min` and `max` for a number, or `labels` for an enumeration. */
export type TelemetryCheck = {
  kind: "check";
  parameter: string;
  min: number | null;
  max: number | null;
  labels: string[] | null;
  note: string | null;
};

/** One step of a Procedure. */
export type Step = Instruction | CommandStep | TelemetryCheck;

/** How a run stands. */
export type RunOutcome = "ACTIVE" | "COMPLETED" | "ABORTED";

/** A run as the past runs card and the Procedure list show it. */
export type RunSummary = {
  id: number;
  procedure_id: string;
  version: number;
  title: string;
  started_at: string;
  ended_at: string | null;
  outcome: RunOutcome;
  reason: string | null;
};

/** One Procedure file; `problem` says why it can't be run, and it then has no steps. */
export type Procedure = {
  id: string;
  title: string;
  version: number | null;
  purpose: string | null;
  steps: Step[];
  problem: string | null;
  /** Its newest run, if it has run. */
  last_run: RunSummary | null;
};

/** How a step ended. */
export type StepOutcome = "SIGNED OFF" | "SKIPPED" | "PASS" | "FAIL" | "FAILED";

/** A step that has opened: when, and once done, its outcome and what was seen. */
export type StepRecord = {
  index: number;
  opened_at: string;
  done_at: string | null;
  outcome: StepOutcome | null;
  reason: string | null;
  value: string | null;
  command_id: string | null;
  command_outcome: string | null;
  /** Who did it; none for what no person did, or from before there were accounts. */
  by?: MadeBy | null;
};

/** What the current Telemetry check sees now: a fresh value and its verdict, or nothing yet. */
export type CheckReading = {
  value: string | null;
  received_at: string | null;
  outcome: "PASS" | "FAIL" | null;
};

/** One run, with a copy of its Procedure's steps as they were when it started. */
export type Run = {
  id: number;
  procedure_id: string;
  version: number;
  title: string;
  steps: Step[];
  started_at: string;
  ended_at: string | null;
  outcome: RunOutcome;
  reason: string | null;
  /** The steps opened so far, in order; while ACTIVE, the last is the current one. */
  step_records: StepRecord[];
  /** While the current step is a Telemetry check, what it sees now. */
  reading: CheckReading | null;
  /** Who started it, and who signed off its last step or aborted it. */
  by?: MadeBy | null;
  ended_by?: MadeBy | null;
};

const STEP_OUTCOMES: readonly string[] = ["SIGNED OFF", "SKIPPED", "PASS", "FAIL", "FAILED"];
const RUN_OUTCOMES: readonly string[] = ["ACTIVE", "COMPLETED", "ABORTED"];

const isText = (value: unknown): value is string => typeof value === "string";
const isTextOrNull = (value: unknown) => value === null || isText(value);
const isNumberOrNull = (value: unknown) => value === null || typeof value === "number";
const isTime = (value: unknown) => isText(value) && !Number.isNaN(Date.parse(value));
const isTimeOrNull = (value: unknown) => value === null || isTime(value);

function isStep(value: unknown): value is Step {
  const step = value as Record<string, unknown> | null;
  if (!step || !isTextOrNull(step.note)) return false;
  switch (step.kind) {
    case "instruction":
      return isText(step.text);
    case "command":
      return (
        isText(step.name) &&
        typeof step.args === "object" &&
        step.args !== null &&
        Object.values(step.args).every(isTextOrNull)
      );
    case "check":
      return (
        isText(step.parameter) &&
        isNumberOrNull(step.min) &&
        isNumberOrNull(step.max) &&
        (step.labels === null || (Array.isArray(step.labels) && step.labels.every(isText)))
      );
    default:
      return false;
  }
}

function isRunSummary(value: unknown): value is RunSummary {
  const run = value as Record<string, unknown> | null;
  return (
    !!run &&
    typeof run.id === "number" &&
    isText(run.procedure_id) &&
    typeof run.version === "number" &&
    isText(run.title) &&
    isTime(run.started_at) &&
    isTimeOrNull(run.ended_at) &&
    RUN_OUTCOMES.includes(run.outcome as string) &&
    isTextOrNull(run.reason)
  );
}

function isProcedure(value: unknown): value is Procedure {
  const procedure = value as Record<string, unknown> | null;
  return (
    !!procedure &&
    isText(procedure.id) &&
    isText(procedure.title) &&
    isNumberOrNull(procedure.version) &&
    isTextOrNull(procedure.purpose) &&
    Array.isArray(procedure.steps) &&
    procedure.steps.every(isStep) &&
    isTextOrNull(procedure.problem) &&
    (procedure.last_run === null || isRunSummary(procedure.last_run))
  );
}

function isStepRecord(value: unknown): value is StepRecord {
  const record = value as Record<string, unknown> | null;
  return (
    !!record &&
    typeof record.index === "number" &&
    isTime(record.opened_at) &&
    isTimeOrNull(record.done_at) &&
    (record.outcome === null || STEP_OUTCOMES.includes(record.outcome as string)) &&
    isTextOrNull(record.reason) &&
    isTextOrNull(record.value) &&
    isTextOrNull(record.command_id) &&
    isTextOrNull(record.command_outcome) &&
    isMadeBy(record.by)
  );
}

function isReading(value: unknown): value is CheckReading {
  const reading = value as Record<string, unknown> | null;
  return (
    !!reading &&
    isTextOrNull(reading.value) &&
    isTimeOrNull(reading.received_at) &&
    (reading.outcome === null || reading.outcome === "PASS" || reading.outcome === "FAIL")
  );
}

function isRun(value: unknown): value is Run {
  const run = value as Record<string, unknown> | null;
  return (
    !!run &&
    typeof run.id === "number" &&
    isText(run.procedure_id) &&
    typeof run.version === "number" &&
    isText(run.title) &&
    Array.isArray(run.steps) &&
    run.steps.every(isStep) &&
    isTime(run.started_at) &&
    isTimeOrNull(run.ended_at) &&
    RUN_OUTCOMES.includes(run.outcome as string) &&
    isTextOrNull(run.reason) &&
    Array.isArray(run.step_records) &&
    run.step_records.length > 0 &&
    run.step_records.every(isStepRecord) &&
    (run.reading === null || isReading(run.reading)) &&
    isMadeBy(run.by) &&
    isMadeBy(run.ended_by)
  );
}

/** Check the ops service's list of Procedures. */
export function parseProcedures(body: unknown): Procedure[] {
  if (!Array.isArray(body) || !body.every(isProcedure)) throw new Error("Not a Procedures answer");
  return body;
}

/** Check the newest runs. */
export function parseRunSummaries(body: unknown): RunSummary[] {
  if (!Array.isArray(body) || !body.every(isRunSummary)) throw new Error("Not a list of runs");
  return body;
}

/** Check a run. */
export function parseRun(body: unknown): Run {
  if (!isRun(body)) throw new Error("Not a run");
  return body;
}

/** Check the answer for the active run, which is null when none is. */
export function parseActiveRun(body: unknown): Run | null {
  return body === null ? null : parseRun(body);
}

async function changeRun(url: string, body: object, method = "POST"): Promise<Run> {
  let response: Response;
  try {
    response = await askThrax(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    // A refusal says why, in words S10 can show: "Finish or abort Checklist first."
    const detail = (answer as { detail?: unknown } | null)?.detail;
    throw new Error(isText(detail) ? detail : "Couldn't reach the ops service. Try again.");
  }
  return parseRun(answer);
}

/** Start a run of a Procedure; rejects with the reason when another run is active. */
export function startRun(addresses: MissionAddresses, procedureId: string): Promise<Run> {
  return changeRun(
    opsMissionUrl(addresses, `${PROCEDURES_PATH}/${encodeURIComponent(procedureId)}/runs`),
    {},
  );
}

/** Sign off the run's step `index`; `fail` fails a Telemetry check with no fresh value. */
export function signOffStep(
  addresses: MissionAddresses,
  run: Run,
  index: number,
  fail = false,
): Promise<Run> {
  return changeRun(runUrl(addresses, run.id, `/steps/${index}/sign-off`), { fail });
}

/** Record the Command a Command step sent, by its Yamcs id, as soon as it is sent. */
export function recordStepCommand(
  addresses: MissionAddresses,
  run: Run,
  index: number,
  commandId: string,
): Promise<Run> {
  return changeRun(
    runUrl(addresses, run.id, `/steps/${index}/command`),
    { command_id: commandId },
    "PUT",
  );
}

/** Skip the run's step `index`, saying why. */
export function skipStep(
  addresses: MissionAddresses,
  run: Run,
  index: number,
  reason: string,
): Promise<Run> {
  return changeRun(runUrl(addresses, run.id, `/steps/${index}/skip`), { reason });
}

/** End the run ABORTED, saying why. */
export function abortRun(addresses: MissionAddresses, run: Run, reason: string): Promise<Run> {
  return changeRun(runUrl(addresses, run.id, "/abort"), { reason });
}
