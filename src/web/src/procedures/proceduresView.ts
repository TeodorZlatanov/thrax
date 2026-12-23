import type { MadeBy } from "../names/madeBy";
import type { CommandStage, HistoryRow } from "../commanding/commandingView";
import { PARAMETERS } from "../telemetry/parameters";
import type {
  CheckReading,
  CommandStep,
  Procedure,
  Run,
  RunOutcome,
  RunSummary,
  Step,
  StepOutcome,
  TelemetryCheck,
} from "./proceduresApi";

/** Where a step stands in its run. */
export type StepState = "done" | "current" | "later";

/** The colour of a done step's circle and chip: green, amber or red. */
export type OutcomeTone = "nominal" | "warning" | "alarm";

/** One step of the run card. */
export type StepRow = {
  index: number;
  /** "3", as the numbered circle shows it. */
  number: string;
  step: Step;
  /** What the step is: its instruction, "SET_MODE · mode NOMINAL", "BAT_SOC at least 30%". */
  text: string;
  state: StepState;
  outcome: StepOutcome | null;
  tone: OutcomeTone | null;
  /** When it was done, UTC "14:02:41". */
  doneAt: string | null;
  reason: string | null;
  value: string | null;
  /** How a Command step's Command's verification ended, once it is signed off. */
  verification: string | null;
  by: MadeBy | null;
};

const OUTCOME_TONES: Record<StepOutcome, OutcomeTone> = {
  "SIGNED OFF": "nominal",
  PASS: "nominal",
  SKIPPED: "warning",
  FAIL: "alarm",
  FAILED: "alarm",
};

/** A UTC time of day, "14:02:41". */
export const utcTime = (iso: string) => new Date(iso).toISOString().slice(11, 19);

function withUnit(number: number, parameter: string): string {
  const unit = PARAMETERS.find((each) => each.name === parameter)?.unit ?? "";
  if (unit === "%" || unit === "°") return `${number}${unit}`;
  return unit ? `${number} ${unit}` : String(number);
}

/** A recorded value with its parameter's unit: "88.25%", "NOMINAL". */
export function valueText(value: string, parameter: string): string {
  const number = Number(value);
  return value.trim() !== "" && Number.isFinite(number) ? withUnit(number, parameter) : value;
}

/** What a Telemetry check expects, in words: "at least 30%", "between 0 and 45 °C", "NOMINAL". */
export function rangeText(check: TelemetryCheck): string {
  if (check.labels) return check.labels.join(" or ");
  const { min, max, parameter } = check;
  if (min !== null && max !== null) {
    return `between ${min} and ${withUnit(max, parameter)}`;
  }
  if (min !== null) return `at least ${withUnit(min, parameter)}`;
  if (max !== null) return `at most ${withUnit(max, parameter)}`;
  return "any value";
}

/** A step in one line: the instruction, the Command and its arguments, or the check. */
export function stepText(step: Step): string {
  switch (step.kind) {
    case "instruction":
      return step.text;
    case "command": {
      const args = Object.entries(step.args).map(
        ([name, value]) => `${name} ${value ?? "(you fill it in)"}`,
      );
      return args.length ? `${step.name} · ${args.join(", ")}` : step.name;
    }
    case "check":
      return `${step.parameter} ${rangeText(step)}`;
  }
}

/** The run card's steps in order: the done ones with their outcome, the current one, the rest. */
export function stepRows(run: Run): StepRow[] {
  const records = new Map(run.step_records.map((record) => [record.index, record]));
  const currentIndex = run.outcome === "ACTIVE" ? run.step_records.at(-1)?.index : undefined;
  return run.steps.map((step, index) => {
    const record = records.get(index);
    let state: StepState = "later";
    if (index === currentIndex) state = "current";
    else if (record?.outcome) state = "done";
    const outcome = record?.outcome ?? null;
    return {
      index,
      number: String(index + 1),
      step,
      text: stepText(step),
      state,
      outcome,
      tone: outcome && OUTCOME_TONES[outcome],
      doneAt: record?.done_at ? utcTime(record.done_at) : null,
      by: record?.by ?? null,
      reason: record?.reason ?? null,
      verification: record?.command_outcome ?? null,
      value: record?.value
        ? valueText(record.value, step.kind === "check" ? step.parameter : "")
        : null,
    };
  });
}

/** The current step of an active run, or null once it has ended. */
export function currentIndex(run: Run): number | null {
  return run.outcome === "ACTIVE" ? (run.step_records.at(-1)?.index ?? null) : null;
}

/** What the current Telemetry check shows, and what Sign off records. */
export type CheckView =
  | { kind: "waiting"; line: string }
  | { kind: "fresh"; value: string; outcome: "PASS" | "FAIL"; tone: OutcomeTone; line: string };

/** A check waiting for its first fresh value, or that value with PASS or FAIL. */
export function checkView(
  check: TelemetryCheck,
  reading: CheckReading | null,
  openedAt: string,
): CheckView {
  if (!reading || reading.value === null || reading.outcome === null) {
    return { kind: "waiting", line: `Waiting for a value received after ${utcTime(openedAt)} UTC` };
  }
  return {
    kind: "fresh",
    value: valueText(reading.value, check.parameter),
    outcome: reading.outcome,
    tone: OUTCOME_TONES[reading.outcome],
    line: reading.received_at ? `Received ${utcTime(reading.received_at)} UTC` : "",
  };
}

const ENDED_STAGES: readonly CommandStage[] = ["COMPLETED", "FAILED", "TIMED OUT", "REMOVED"];

/** Where the current Command step stands: not sent, or sent with its stage in the history. */
export type CommandStepView =
  | { phase: "unsent" }
  | {
      phase: "sent";
      /** The history row, or null until Yamcs's history lists the Command. */
      row: HistoryRow | null;
      /** Its verification has ended, so it can be signed off. */
      ended: boolean;
    };

/** The Command step's state, from the Command it sent and S5's command history rows. */
export function commandStepView(
  commandId: string | null,
  history: readonly HistoryRow[] | null,
): CommandStepView {
  if (commandId === null) return { phase: "unsent" };
  const row = history?.find((each) => each.id === commandId) ?? null;
  return { phase: "sent", row, ended: row !== null && ENDED_STAGES.includes(row.stage) };
}

/** The Command form's values as the step gives them; an open argument starts empty. */
export function stepValues(step: CommandStep): Record<string, string> {
  return Object.fromEntries(Object.entries(step.args).map(([name, value]) => [name, value ?? ""]));
}

const RUN_TONES: Record<RunOutcome, "info" | "nominal" | "warning"> = {
  ACTIVE: "info",
  COMPLETED: "nominal",
  ABORTED: "warning",
};

/** A UTC time, "14:02:11", with its day before it when it isn't `nowMs`'s UTC day. */
export function dayTime(iso: string, nowMs: number): string {
  const at = new Date(iso).toISOString();
  const time = at.slice(11, 19);
  return at.slice(0, 10) === new Date(nowMs).toISOString().slice(0, 10)
    ? time
    : `${at.slice(0, 10)} ${time}`;
}

/** One row of the past runs card. */
export type PastRunRow = {
  id: number;
  /** "Checklist v2". */
  procedure: string;
  started: string;
  /** When it ended, or "Running" while it is active. */
  ended: string;
  outcome: RunOutcome;
  tone: "info" | "nominal" | "warning";
};

/** The past runs card's rows, as the ops service lists them, newest first. */
export function pastRunRows(runs: readonly RunSummary[], nowMs: number): PastRunRow[] {
  return runs.map((run) => ({
    id: run.id,
    procedure: `${run.title} v${run.version}`,
    started: dayTime(run.started_at, nowMs),
    ended: run.ended_at ? dayTime(run.ended_at, nowMs) : "Running",
    outcome: run.outcome,
    tone: RUN_TONES[run.outcome],
  }));
}

/** When a Procedure last ran and how that run ended: "Last run 14:02:11 · COMPLETED". */
export function lastRunText(procedure: Procedure, nowMs: number): string {
  const run = procedure.last_run;
  if (!run) return "Never run";
  return `Last run ${dayTime(run.started_at, nowMs)} · ${run.outcome}`;
}

/** S10's header line: "Running: Safe mode recovery v1 · step 3 of 7", or that none is. */
export function headerLine(active: Run | null): string {
  if (!active) return "No run active";
  const index = currentIndex(active) ?? 0;
  return `Running: ${active.title} v${active.version} · step ${index + 1} of ${active.steps.length}`;
}

/** Why a Procedure can't be started now, or null when it can. */
export function startProblem(procedure: Procedure, active: Run | null): string | null {
  if (procedure.problem !== null) return `Can't be run: ${procedure.problem}`;
  if (active) return `Finish or abort ${active.title} first.`;
  return null;
}
